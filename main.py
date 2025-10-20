import sqlite3
from datetime import datetime
from new_db import start_day
import os
import customtkinter as ctk
import re
import pandas as pd
from googleapiclient.discovery import build
from google.oauth2 import service_account
from googleapiclient.errors import HttpError


# --- GLOBAL CONFIGURATION ---
DB_FILE_NAME = "rfid_project.db" 
TEXT_FILE_NAME = "name.txt"
WELCOME_MESSAGE = "Welcommen"

# --- COLOR PALETTE ---
BLACK_COLOR = "#000000" 
WHITE_COLOR = "#FFFFFF" 
ACCENT_COLOR = "#71119E" 
LILAC_COLOR = "#C8A2C8"
SECONDARY_COLOR = "#ECEEE5" 

# --- GOOGLE SHEETS CONFIGURATION ---
SERVICE_ACCOUNT_FILE = 'service_account_credentials.json'
SCOPES = [
    'https://www.googleapis.com/auth/spreadsheets',
    'https://www.googleapis.com/auth/drive.file' # Retained for compatibility, Sheets scope is primary
]
# NOTE: This ID MUST be verified in the browser between /d/ and /edit from sheets page. 
SPREADSHEET_ID = 'your_google_sheet_id_here'  # Replace with your actual Google Sheet ID


# --- DATABASE UTILITY FUNCTIONS ---

def does_rfid_exist(rfid_code: str) -> bool:
    """
    Checks if a given RFID code exists in the 'rfid' column of the 'records' table.

    Args:
        rfid_code (str): The RFID code string to search for.

    Returns:
        bool: True if the RFID is found, False otherwise.
    """
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE_NAME)
        cursor = conn.cursor()
        sql = "SELECT COUNT(*) FROM records WHERE rfid = ?"
        cursor.execute(sql, (rfid_code,))
        count = cursor.fetchone()[0]
        return count > 0
    except sqlite3.OperationalError as e:
        print(f"Error: Database operation failed. ({e})")
        return False
    except sqlite3.Error as e:
        print(f"Database error occurred: {e}")
        return False
    finally:
        if conn:
            conn.close()


def check_input(rfid_code: str) -> bool:
    """Checks if the RFID code is exactly 10 characters long."""
    return len(rfid_code) == 10


def zero_to_one(rfid_code: str):
    """
    Updates the attendance status (0 to 1) for the record associated with the 
    given RFID code in the latest daily attendance column (D_YYYY_MM_DD).
    
    Args:
        rfid_code (str): The RFID code of the user whose attendance is to be marked.
    """
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE_NAME)
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(records)")
        column_info = cursor.fetchall()
        attendance_columns = sorted([info[1] for info in column_info if info[1].startswith('D_')])
        
        if not attendance_columns:
            print("Operation Failed: No daily attendance column (D_YYYY_MM_DD) found in the database. Did you run start_day()?")
            return

        latest_attendance_column = attendance_columns[-1]

        update_sql = f"""
            UPDATE records 
            SET {latest_attendance_column} = '1'
            WHERE rfid = ?
        """
        
        cursor.execute(update_sql, (rfid_code,))
        conn.commit()
        
        if cursor.rowcount > 0:
            print(f"Success: Record with RFID '{rfid_code}' marked '1' in column '{latest_attendance_column}'.")
        else:
            print(f"Update Failed: No record found with RFID '{rfid_code}' to mark attendance.")

    except sqlite3.OperationalError as e:
        print(f"Error: Database operation failed. ({e})")
    except sqlite3.Error as e:
        print(f"Database error occurred: {e}")
    finally:
        if conn:
            conn.close()


def update_attendance_db(rfid_code: str, column_name: str, new_status: str) -> bool:
    """
    Manually updates a specific daily attendance column (D_YYYY_MM_DD) for a user.
    
    Args:
        rfid_code (str): The RFID code of the user to update.
        column_name (str): The target attendance column name (e.g., D_2024_01_15).
        new_status (str): The new attendance status ('0' or '1').
        
    Returns:
        bool: True if the update was successful, False otherwise.
    """
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE_NAME)
        cursor = conn.cursor()

        # Input validation for security
        if not column_name.startswith('D_') or not re.match(r'^D_\d{4}_\d{2}_\d{2}$', column_name):
             raise ValueError("Invalid column name format.")
        
        if new_status not in ('0', '1'):
             raise ValueError("Invalid status value. Must be '0' or '1'.")
        
        update_sql = f"""
            UPDATE records 
            SET {column_name} = ?
            WHERE rfid = ?
        """
        
        cursor.execute(update_sql, (new_status, rfid_code))
        conn.commit()
        
        if cursor.rowcount > 0:
            print(f"Success: RFID '{rfid_code}' for '{column_name}' updated to '{new_status}'.")
            return True
        else:
            print(f"Update Failed: No record found with RFID '{rfid_code}'.")
            return False

    except ValueError as e:
        print(f"Error: Invalid parameter. ({e})")
        return False
    except sqlite3.Error as e:
        print(f"Database error occurred: {e}")
        return False
    finally:
        if conn:
            conn.close()


def get_person_db(rfid_code: str) -> str | None:
    """
    Retrieves the name of the person associated with the given RFID code.

    Args:
        rfid_code (str): The RFID code string to search for.

    Returns:
        str | None: The name of the person if found, None otherwise.
    """
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE_NAME)
        cursor = conn.cursor()
        sql = "SELECT name FROM records WHERE rfid = ?"
        cursor.execute(sql, (rfid_code,))
        result = cursor.fetchone()
        return result
    except sqlite3.Error as e:
        print(f"Database error occurred: {e}")
        return None
    finally:
        if conn:
            conn.close()


def push_data_to_google_sheet(spreadsheet_id: str, sheet_name: str = "Sayfa1") -> bool:
    """
    Pulls all attendance data from the SQLite DB and overwrites the target Google Sheet.
    
    Args:
        spreadsheet_id (str): The ID of the target Google Sheet file.
        sheet_name (str): The name of the sheet tab to write to (e.g., 'Sheet1').
        
    Returns:
        bool: True if the operation was successful, False otherwise.
    """
    conn = None
    try:
        # 1. Pull data using Pandas
        conn = sqlite3.connect(DB_FILE_NAME)
        df = pd.read_sql_query("SELECT * FROM records", conn)
        
        # 2. Convert DataFrame to API format (List of Lists)
        values_to_write = [df.columns.tolist()] + df.values.tolist()
        
        # 3. Authenticate and build service
        credentials = service_account.Credentials.from_service_account_file(
            SERVICE_ACCOUNT_FILE, scopes=SCOPES)
        service = build('sheets', 'v4', credentials=credentials)
        
        # 4. Define the range and execute the UPDATE (Overwrites existing data starting at A1)
        range_name = f'{sheet_name}!A1' 
        
        result = service.spreadsheets().values().update(
            spreadsheetId=spreadsheet_id, 
            range=range_name,
            valueInputOption='USER_ENTERED',
            body={'values': values_to_write}
        ).execute()

        print(f"SUCCESS: Data written to Google Sheet. Updated cells: {result.get('updatedCells')}")
        return True

    except HttpError as e:
        # Specific error handling for Google API issues (e.g., 404, 403)
        print(f"GOOGLE SHEETS WRITE ERROR (HTTP): {e}")
        print("Please check SPREADSHEET_ID, Sheet Name, and ensure the Service Account has 'Editor' access.")
        return False
    except Exception as e:
        print(f"GOOGLE SHEETS WRITE ERROR (GENERAL): {e}")
        return False
    finally:
        if conn:
            conn.close()


def save_new_register(name: str, rfid_code: str):
    """
    Registers a new person/RFID combination or updates the RFID for an existing person 
    if the existing record has a NULL RFID. Used primarily in the main attendance loop.

    Args:
        name (str): The person's full name.
        rfid_code (str): The RFID code to be assigned.
    """
    conn = None
    name_stripped = name.strip()
    
    if does_rfid_exist(rfid_code):
        print(f"Error: RFID '{rfid_code}' is already assigned. Cannot use.")
        return

    try:
        conn = sqlite3.connect(DB_FILE_NAME)
        cursor = conn.cursor()

        search_sql = "SELECT rfid FROM records WHERE name = ?"
        cursor.execute(search_sql, (name_stripped,))
        result = cursor.fetchone()

        if result:
            current_rfid = result[0]
            
            if current_rfid is None:
                # Update: Name found, but RFID is NULL -> ASSIGN NEW RFID
                update_sql = "UPDATE records SET rfid = ? WHERE name = ?"
                cursor.execute(update_sql, (rfid_code, name_stripped))
                conn.commit()
                print(f"Success: RFID '{rfid_code}' assigned to existing user '{name_stripped}'.")
            else:
                # Warning: Name found, and RFID is already set -> NO ACTION
                print(f"Warning: User '{name_stripped}' already has RFID '{current_rfid}' assigned. No change made.")
        else:
            # Insert: Add new record to DB and append name to name.txt
            insert_sql = "INSERT INTO records (name, rfid) VALUES (?, ?)"
            
            try:
                cursor.execute(insert_sql, (name_stripped, rfid_code))
                conn.commit()
                print(f"Success: New user '{name_stripped}' with RFID '{rfid_code}' registered.")
                
                with open(TEXT_FILE_NAME, 'a', encoding='utf-8') as f:
                    f.write(f"\n{name_stripped}")
                print(f"Success: New name '{name_stripped}' appended to '{TEXT_FILE_NAME}'.")
                
            except sqlite3.IntegrityError:
                print(f"Error: Database integrity constraint failed for '{name_stripped}'.")
            except FileNotFoundError:
                print(f"Warning: Could not write to '{TEXT_FILE_NAME}'. DB record was added.")
                
    except sqlite3.Error as e:
        print(f"A general database error occurred: {e}")
    finally:
        if conn:
            conn.close()


# --- TKINTER/CUSTOMTKINTER APPLICATION CLASSES ---

class AdminLoginWindow(ctk.CTkToplevel):
    """Admin login window to restrict access to the Admin Panel."""
    ADMIN_PASSWORD = "admin123"

    def __init__(self, master):
        super().__init__(master)
        self.title("Admin Girişi")
        self.geometry("350x200")
        self.transient(master)
        self.grab_set()
        self.master = master
        
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure((0, 1, 2, 3), weight=1)

        ctk.CTkLabel(self, text="Admin Paneli Şifresi:", font=ctk.CTkFont(size=16)).grid(row=0, column=0, pady=(15, 5))
        
        self.password_entry = ctk.CTkEntry(self, show="*", width=200)
        self.password_entry.grid(row=1, column=0, pady=5)
        self.password_entry.bind('<Return>', self.check_password)
        self.password_entry.focus_set()

        ctk.CTkButton(self, text="Giriş Yap", command=self.check_password).grid(row=2, column=0, pady=10)
        
        self.message_label = ctk.CTkLabel(self, text="", text_color="red")
        self.message_label.grid(row=3, column=0, pady=(0, 10))

    def check_password(self, event=None):
        """Validates the entered password."""
        entered_password = self.password_entry.get()
        if entered_password == self.ADMIN_PASSWORD:
            self.destroy()
            AdminPanel(self.master) 
        else:
            self.message_label.configure(text="Hatalı Şifre.")
            self.password_entry.delete(0, 'end')
            self.password_entry.focus_set()

    def destroy(self):
        self.grab_release()
        super().destroy()


class AdminPanel(ctk.CTkToplevel):
    """The main administrative interface for managing RFID data and attendance records."""
    def __init__(self, master):
        super().__init__(master)
        self.title("Admin Panel")
        self.geometry("800x600")
        self.transient(master)
        self.grab_set()
        
        self.protocol("WM_DELETE_WINDOW", self.close_admin_panel)
        
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(self, text="Yönetici Paneli", 
                     font=ctk.CTkFont(size=24, weight="bold"), 
                     text_color=ACCENT_COLOR).grid(row=0, column=0, pady=20)

        self.button_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.button_frame.grid(row=1, column=0, padx=20, pady=10, sticky="n")
        
        self.detail_frame = ctk.CTkFrame(self, fg_color=LILAC_COLOR)
        self.detail_frame.grid(row=2, column=0, padx=20, pady=(0, 20), sticky="nsew")
        self.detail_frame.grid_columnconfigure(0, weight=1)
        self.detail_frame.grid_rowconfigure(0, weight=1)

        # --- ADMIN BUTTONS ---
        ctk.CTkButton(self.button_frame, text="RFID Yenile/Değiştir", 
                      command=self.show_rfid_update_screen).pack(pady=5, padx=10, fill='x')
        
        ctk.CTkButton(self.button_frame, text="Manuel Katılım/Yoklama Değiştir", 
                      command=self.show_manual_poll_screen).pack(pady=5, padx=10, fill='x')
        
        ctk.CTkButton(self.button_frame, text="Push Day (Veri Dışa Aktar)", 
                      command=self.show_export_screen, 
                      fg_color="darkgreen", hover_color="#006400").pack(pady=5, padx=10, fill='x')
        
        ctk.CTkButton(self.button_frame, text="Yeni Gün Başlat (Start Day)", 
                      command=self.execute_start_day, 
                      fg_color="#0099CC", hover_color="#0077A0").pack(pady=5, padx=10, fill='x')
        
        self.current_rfid_update_state = "SELECT_PERSON"
        self.current_person_to_update = None

    def close_admin_panel(self):
        """Closes the admin panel and resets the main application screen."""
        self.master.init_main_screen()
        self.grab_release()
        self.destroy()

    def clear_detail_frame(self):
        """Clears all widgets from the detail display frame."""
        for widget in self.detail_frame.winfo_children():
            widget.destroy()
    
    def get_attendance_columns(self):
        """Retrieves all daily attendance columns (D_YYYY_MM_DD) from the DB."""
        conn = None
        columns = []
        try:
            conn = sqlite3.connect(DB_FILE_NAME)
            cursor = conn.cursor()
            cursor.execute("PRAGMA table_info(records)")
            columns = sorted([info[1] for info in cursor.fetchall() if info[1].startswith('D_')], reverse=True)
        except sqlite3.Error as e:
            print(f"Error fetching columns from DB: {e}")
        finally:
            if conn:
                conn.close()
        return columns

    def execute_start_day(self):
        """Calls the external start_day function to create a new attendance column."""
        self.clear_detail_frame()
        
        start_day_frame = ctk.CTkFrame(self.detail_frame, fg_color=SECONDARY_COLOR)
        start_day_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        start_day_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(start_day_frame, text="Gün Başlatma İşlemi", 
                     font=ctk.CTkFont(size=20, weight="bold"), 
                     text_color=ACCENT_COLOR).pack(pady=10)
        
        try:
            start_day_success = start_day() 
            
            if start_day_success is not False:
                status_message = f"SUCCESS! New Attendance Day Started ({datetime.now().strftime('D_%Y_%m_%d')})."
                color = "green"
                self.master.load_db_cache() 
            else:
                status_message = "ERROR: Failed to start the day. (Check console output from start_day())."
                color = "red"
                
        except NameError:
            status_message = "ERROR: 'start_day' function is missing. Check new_db import."
            color = "red"
        except Exception as e:
            status_message = f"UNEXPECTED ERROR: Could not start the day. ({e})"
            color = "red"

        ctk.CTkLabel(start_day_frame, text=status_message, 
                     text_color=color, 
                     font=ctk.CTkFont(size=16, weight="bold")).pack(pady=20, padx=20)
        
        self.after(1000, self.clear_detail_frame)

    def show_export_screen(self):
        """Displays the interface for pushing data to Google Sheets."""
        self.clear_detail_frame()
        
        export_frame = ctk.CTkFrame(self.detail_frame, fg_color=SECONDARY_COLOR)
        export_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        export_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(export_frame, text="Push Data to Google Sheets (Overwrite)", 
                     font=ctk.CTkFont(size=18, weight="bold"), 
                     text_color=ACCENT_COLOR).pack(pady=10)
        
        ctk.CTkLabel(export_frame, text="1. Target Sheets ID:", text_color=BLACK_COLOR).pack(pady=(10, 0))
        self.sheet_id_entry = ctk.CTkEntry(export_frame, width=500)
        self.sheet_id_entry.insert(0, SPREADSHEET_ID) 
        self.sheet_id_entry.pack(pady=5)

        ctk.CTkLabel(export_frame, text="2. Target Sheet Name (Tab Name):", text_color=BLACK_COLOR).pack(pady=(10, 0))
        self.sheet_name_entry = ctk.CTkEntry(export_frame, width=500)
        self.sheet_name_entry.insert(0, "Sayfa1") 
        self.sheet_name_entry.pack(pady=5)
        
        ctk.CTkButton(export_frame, 
                      text="OVERWRITE SHEETS WITH DB DATA", 
                      command=self.execute_export,
                      fg_color="#4285F4", hover_color="#3c79e6").pack(pady=20)
                      
        self.export_status_label = ctk.CTkLabel(export_frame, text="", text_color="black")
        self.export_status_label.pack(pady=5)

    def execute_export(self):
        """Executes the data push operation to Google Sheets."""
        spreadsheet_id = self.sheet_id_entry.get().strip()
        sheet_name = self.sheet_name_entry.get().strip()
        
        if not spreadsheet_id:
            self.export_status_label.configure(text="ERROR: Sheets ID cannot be empty.", text_color="red")
            return

        self.export_status_label.configure(text="Preparing data and sending to Sheets...", text_color=ACCENT_COLOR)
        self.update_idletasks()
        
        success = push_data_to_google_sheet(spreadsheet_id, sheet_name)
        
        if success:
            self.export_status_label.configure(text="SUCCESS! Data successfully pushed to Sheets.", text_color="green")
        else:
            self.export_status_label.configure(text="ERROR: Writing to Sheets failed. Check console for details.", text_color="red")

    def show_manual_poll_screen(self):
        """Displays the screen for manually editing attendance records."""
        self.clear_detail_frame()
        
        manual_poll_frame = ctk.CTkFrame(self.detail_frame, fg_color=SECONDARY_COLOR)
        manual_poll_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        manual_poll_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(manual_poll_frame, text="1. Katılımı Düzenlenecek Kişiyi Seçin", 
                     font=ctk.CTkFont(size=18, weight="bold"), 
                     text_color=ACCENT_COLOR).pack(pady=10)

        # Arama Bölümü
        search_frame = ctk.CTkFrame(manual_poll_frame, fg_color="transparent")
        search_frame.pack(padx=20, pady=5, fill="x")
        search_frame.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(search_frame, text="Ara:", text_color=ACCENT_COLOR).grid(row=0, column=0, padx=(0, 5), sticky="w")
        self.poll_search_entry = ctk.CTkEntry(search_frame, placeholder_text="İsim veya RFID ile ara...", width=400)
        self.poll_search_entry.grid(row=0, column=1, sticky="ew")
        
        self.poll_search_entry.bind('<KeyRelease>', lambda e: self.update_poll_person_list(self.poll_search_entry.get()))

        # Kişi Listesini Görüntüleme
        self.poll_person_list_frame = ctk.CTkScrollableFrame(manual_poll_frame, label_text="Kayıtlı Kişiler (Sadece RFID'si Olanlar)", width=500)
        self.poll_person_list_frame.pack(padx=20, pady=10, fill="both", expand=True)
        self.poll_person_list_frame.columnconfigure(0, weight=1)
        
        self.update_poll_person_list()

    def update_poll_person_list(self, search_term=""):
        """Updates the list of registered users based on the search term."""
        search_term = search_term.lower().strip()
        
        for widget in self.poll_person_list_frame.winfo_children():
            widget.destroy()
            
        self.master.load_db_cache()
        
        found_count = 0
        assigned_users = {name: rfid for name, rfid in self.master.name_cache.items() if rfid}
        
        for name, rfid in assigned_users.items():
            rfid_display = rfid
            
            if search_term and not (search_term in name.lower() or search_term in rfid_display.lower()):
                continue

            found_count += 1
            btn = ctk.CTkButton(self.poll_person_list_frame, 
                                text=f"{name} | RFID: {rfid_display}", 
                                command=lambda n=name, r=rfid: self.select_person_for_poll_update(n, r),
                                fg_color=WHITE_COLOR, text_color=BLACK_COLOR, hover_color=LILAC_COLOR)
            btn.pack(pady=2, padx=5, fill='x')

        if found_count == 0:
            ctk.CTkLabel(self.poll_person_list_frame, text="RFID atanmış kişi bulunamadı.", text_color="gray").pack(pady=10)

    def select_person_for_poll_update(self, name: str, rfid: str):
        """Displays all attendance columns for the selected person for manual editing."""
        self.clear_detail_frame()
        self.current_person_to_poll = {'name': name, 'rfid': rfid}
        
        poll_edit_frame = ctk.CTkFrame(self.detail_frame, fg_color=SECONDARY_COLOR)
        poll_edit_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        poll_edit_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(poll_edit_frame, 
                     text=f"2. Katılım Düzenleme: {name} (RFID: {rfid})", 
                     font=ctk.CTkFont(size=18, weight="bold"), 
                     text_color=ACCENT_COLOR).pack(pady=10)
        
        conn = None
        try:
            conn = sqlite3.connect(DB_FILE_NAME)
            cursor = conn.cursor()
            
            attendance_columns = self.get_attendance_columns()
            column_list_sql = ", ".join(attendance_columns)
            
            if not attendance_columns:
                ctk.CTkLabel(poll_edit_frame, text="HATA: Veritabanında günlük katılım sütunu bulunamadı.", text_color="red").pack(pady=10)
                return

            sql = f"SELECT {column_list_sql} FROM records WHERE rfid = ?"
            cursor.execute(sql, (rfid,))
            poll_data = cursor.fetchone()

        except sqlite3.Error as e:
            ctk.CTkLabel(poll_edit_frame, text=f"Veritabanı Hatası: {e}", text_color="red").pack(pady=10)
            return
        finally:
            if conn:
                conn.close()
        
        ctk.CTkButton(poll_edit_frame, text="< Geri Dön (Kişi Seçimi)", 
                      command=self.show_manual_poll_screen,
                      fg_color="gray", hover_color="darkgray").pack(pady=10)

        scroll_frame = ctk.CTkScrollableFrame(poll_edit_frame, label_text="Günlük Katılım Durumu", width=500, height=300)
        scroll_frame.pack(padx=20, pady=10, fill="both", expand=True)
        scroll_frame.columnconfigure(0, weight=1)
        
        for i, column_name in enumerate(attendance_columns):
            current_status = poll_data[i]
            
            date_label = ctk.CTkLabel(scroll_frame, text=column_name.replace('D_', ''), width=100, anchor="w")
            date_label.grid(row=i, column=0, padx=5, pady=2, sticky="w")

            status_text = "VAR" if current_status == '1' else "YOK"
            status_color = "green" if current_status == '1' else "red"
            current_status_label = ctk.CTkLabel(scroll_frame, text=status_text, text_color=status_color)
            current_status_label.grid(row=i, column=1, padx=5, pady=2)
            
            new_status = '0' if current_status == '1' else '1'
            
            btn_text = f"→ { 'YOK' if current_status == '1' else 'VAR' } Yap"
            btn = ctk.CTkButton(scroll_frame, text=btn_text, width=150,
                                command=lambda r=rfid, c=column_name, s=new_status: 
                                    self.execute_poll_update(r, c, s))
            btn.grid(row=i, column=2, padx=5, pady=2, sticky="e")
            
    def execute_poll_update(self, rfid, column, status):
        """Executes the attendance update and refreshes the display."""
        
        if update_attendance_db(rfid, column, status):
            print(f"Attendance updated: {self.current_person_to_poll['name']} - {column} -> {status}")
        else:
            print("Attendance update failed.")
            
        self.select_person_for_poll_update(self.current_person_to_poll['name'], self.current_person_to_poll['rfid'])

    def show_rfid_update_screen(self):
        """Displays the screen for updating/assigning new RFID tags."""
        self.clear_detail_frame()
        self.current_rfid_update_state = "SELECT_PERSON"
        
        rfid_update_frame = ctk.CTkFrame(self.detail_frame, fg_color=SECONDARY_COLOR)
        rfid_update_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        rfid_update_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(rfid_update_frame, text="1. RFID'si Güncellenecek Kişiyi Seçin", 
                     font=ctk.CTkFont(size=18, weight="bold"), 
                     text_color=ACCENT_COLOR).pack(pady=10)
        
        search_frame = ctk.CTkFrame(rfid_update_frame, fg_color="transparent")
        search_frame.pack(padx=20, pady=5, fill="x")
        search_frame.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(search_frame, text="Ara:", text_color=ACCENT_COLOR).grid(row=0, column=0, padx=(0, 5), sticky="w")
        self.search_entry = ctk.CTkEntry(search_frame, placeholder_text="İsim, RFID veya 'NULL' ara...", width=400)
        self.search_entry.grid(row=0, column=1, sticky="ew")
        
        self.search_entry.bind('<KeyRelease>', lambda e: self.update_person_list(self.search_entry.get()))

        self.person_list_frame = ctk.CTkScrollableFrame(rfid_update_frame, label_text="Kayıtlı Kişiler (İsim | Mevcut RFID)", width=500)
        self.person_list_frame.pack(padx=20, pady=10, fill="both", expand=True)
        self.person_list_frame.columnconfigure(0, weight=1)
        
        self.update_person_list()

    def update_person_list(self, search_term=""):
        """Updates the list of all users based on the search term."""
        search_term = search_term.lower().strip()
        
        for widget in self.person_list_frame.winfo_children():
            widget.destroy()
            
        self.master.load_db_cache()
        
        found_count = 0
        
        for name, rfid in self.master.name_cache.items():
            rfid_display = rfid if rfid else "Kart Atanmadı (NULL)"
            display_text = f"{name} | RFID: {rfid_display}"
            
            if search_term and not (search_term in name.lower() or search_term in rfid_display.lower()):
                continue

            found_count += 1
            btn = ctk.CTkButton(self.person_list_frame, 
                                text=display_text, 
                                command=lambda n=name: self.select_person_for_rfid_update(n),
                                fg_color=WHITE_COLOR, text_color=BLACK_COLOR, hover_color=LILAC_COLOR)
            btn.pack(pady=2, padx=5, fill='x')

        if found_count == 0 and search_term:
            ctk.CTkLabel(self.person_list_frame, text="Arama sonucu bulunamadı.", text_color="gray").pack(pady=10)
        elif found_count == 0 and not search_term:
            ctk.CTkLabel(self.person_list_frame, text="Veritabanında kayıtlı kişi bulunamadı.", text_color="gray").pack(pady=10)

    def select_person_for_rfid_update(self, name: str):
        """Moves to the new RFID reading screen for the selected person."""
        self.clear_detail_frame()
        self.current_person_to_update = name
        self.current_rfid_update_state = "READ_NEW_RFID"
        
        read_rfid_frame = ctk.CTkFrame(self.detail_frame, fg_color=SECONDARY_COLOR)
        read_rfid_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        read_rfid_frame.grid_columnconfigure(0, weight=1)
        
        ctk.CTkLabel(read_rfid_frame, 
                     text=f"2. Yeni Kartı Okutun: {name}", 
                     font=ctk.CTkFont(size=18, weight="bold"), 
                     text_color=ACCENT_COLOR).pack(pady=20)
        
        ctk.CTkLabel(read_rfid_frame, text="Please Scan Your Student Card. \n System Will Understand Automatically.", 
                     text_color=BLACK_COLOR).pack(pady=10)
        
        self.new_rfid_entry = ctk.CTkEntry(read_rfid_frame, placeholder_text="Yeni RFID Kodunu Buraya Girin (10 Hane)")
        self.new_rfid_entry.pack(pady=10)
        
        ctk.CTkButton(read_rfid_frame, text="RFID'yi Kaydet ve Güncelle", 
                      command=self.complete_rfid_update,
                      fg_color=ACCENT_COLOR, hover_color=LILAC_COLOR).pack(pady=20)
        
        ctk.CTkButton(read_rfid_frame, text="Geri Dön (Kişi Seçimi)", 
                      command=self.show_rfid_update_screen,
                      fg_color="gray", hover_color="darkgray").pack(pady=10)


    def complete_rfid_update(self):
        """Saves the new RFID code to the selected person's record."""
        new_rfid = self.new_rfid_entry.get().strip().upper()
        name = self.current_person_to_update
        
        if not check_input(new_rfid):
            ctk.CTkLabel(self.detail_frame, text="HATA: RFID kodu 10 karakter olmalı.", text_color="red").grid(row=0, column=0)
            return
            
        conn = None
        try:
            conn = sqlite3.connect(DB_FILE_NAME)
            cursor = conn.cursor()
            
            search_sql = "SELECT name FROM records WHERE rfid = ? AND name != ?"
            cursor.execute(search_sql, (new_rfid, name))
            if cursor.fetchone():
                ctk.CTkLabel(self.detail_frame, text=f"HATA: '{new_rfid}' kodu zaten başka birine atanmış.", text_color="red").grid(row=0, column=0)
                return

            update_sql = "UPDATE records SET rfid = ? WHERE name = ?"
            cursor.execute(update_sql, (new_rfid, name))
            conn.commit()
            
            self.clear_detail_frame()
            ctk.CTkLabel(self.detail_frame, 
                          text=f"BAŞARILI: '{name}' kişisinin RFID'si \n '{new_rfid}' olarak güncellendi.", 
                          text_color="green",
                          font=ctk.CTkFont(size=18, weight="bold")).grid(row=0, column=0)
            
            self.master.load_db_cache()
            self.after(2000, self.show_rfid_update_screen)
            
        except sqlite3.Error as e:
            self.clear_detail_frame()
            ctk.CTkLabel(self.detail_frame, text=f"Veritabanı Hatası: {e}", text_color="red").grid(row=0, column=0)
        finally:
            if conn:
                conn.close()


class RfidApp(ctk.CTk):
    """The main application window for the RFID Attendance System."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        self.title("RFID Attendance System")
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.configure(fg_color=SECONDARY_COLOR)
        
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        self.geometry(f"{screen_width}x{screen_height}+0+0")

        self.is_registration_active = False
        self.rfid_input_buffer = ""
        self.name_cache = {}
        self.after_id = None

        self.main_label = self.create_main_label()
        self.registration_frame = None
        self.suggestion_listbox = None
        
        self.load_db_cache()

        self.bind('<Key>', self.key_press_handler) 
        self.bind('<Control-p>', self.open_admin_menu)

        self.init_main_screen()

    def load_db_cache(self):
        """Loads all names and RFIDs from the DB into the application cache."""
        conn = None
        self.name_cache = {}
        try:
            conn = sqlite3.connect(DB_FILE_NAME)
            cursor = conn.cursor()
            cursor.execute("SELECT name, rfid FROM records") 
            for name, rfid in cursor.fetchall():
                self.name_cache[name] = rfid
        except sqlite3.Error as e:
            print(f"ERROR loading DB cache: {e}")
        finally:
            if conn:
                conn.close()
        print(f"DB Cache Loaded: {len(self.name_cache)} names.")

    def cancel_registration(self):
        """Cancels registration mode and returns to the main welcome screen."""
        if self.registration_frame:
            self.registration_frame.destroy()
            self.registration_frame = None
            
        self.is_registration_active = False
        self.rfid_input_buffer = ""
        
        self.update_screen_message("Registration Canceled. Please scan your card.", BLACK_COLOR)
        self.after_id = self.after(500, self.init_main_screen)
        
    def create_main_label(self):
        """Creates and returns the main welcome/instruction label."""
        label = ctk.CTkLabel(
            self, 
            text="Please Scan Your Student Card", 
            font=ctk.CTkFont(size=40, weight="bold"),
            text_color=BLACK_COLOR
        )
        label.grid(row=0, column=0, padx=20, pady=20)
        return label

    def init_main_screen(self):
        """Resets the screen to the default card-waiting state."""
        if self.after_id:
            self.after_cancel(self.after_id)
            self.after_id = None
            
        if self.registration_frame:
            self.registration_frame.destroy()
            self.registration_frame = None
            
        self.main_label.grid(row=0, column=0, padx=20, pady=20)
        self.main_label.configure(
            text="Please Scan Your Student Card", 
            text_color=BLACK_COLOR
        )
        self.is_registration_active = False

    def key_press_handler(self, event):
        """Captures RFID input characters and processes the code upon ENTER."""
        if self.is_registration_active:
            return 
        
        char = event.char.upper()
        
        if event.keysym == 'Return' or event.keysym == 'KP_Enter':
            if self.rfid_input_buffer:
                self.process_rfid(self.rfid_input_buffer)
            self.rfid_input_buffer = ""
            return
            
        if re.match(r'^[0-9A-F]$', char):
            self.rfid_input_buffer += char

    def open_admin_menu(self, event):
        """Handles the Ctrl+P command to open the password protected admin login."""
        if not self.is_registration_active:
            print("ADMIN MENU ACCESSED: Ctrl+P Pressed.")
            
            self.update_screen_message("Admin Girişi Bekleniyor...", ACCENT_COLOR)
            
            if self.after_id:
                self.after_cancel(self.after_id)
                self.after_id = None
                
            AdminLoginWindow(self)
            
    def update_screen_message(self, message: str, color: str):
        """Updates the main screen label with a custom message and color."""
        self.main_label.configure(
            text=message, 
            text_color=color
        )
        
    def update_screen_error(self, message: str):
        """Displays an error message and schedules a reset to the main screen."""
        self.update_screen_message(message, "red")
        self.after_id = self.after(1500, self.init_main_screen)

    def process_rfid(self, rfid_code: str):
        """Determines action (attendance or registration) based on the RFID code."""
        if not check_input(rfid_code):
            self.update_screen_error("Invalid Card Scanned. Please try again.")
            return

        self.current_rfid_code = rfid_code
        self.rfid_input_buffer = "" 

        if does_rfid_exist(rfid_code):
            # Case 1: RFID Found -> Mark Attendance
            zero_to_one(rfid_code) 
            person_name = get_person_db(rfid_code)
            
            if person_name:
                self.update_screen_success(person_name)
            else:
                self.update_screen_error("Error: RFID found but name lookup failed.")
                
        else:
            # Case 2: RFID Not Found -> Start Registration
            self.update_screen_message("Unregistered Card. Initiating Registration Mode...", BLACK_COLOR)
            self.after(500, self.take_register)
            
    def update_screen_success(self, name):
        """Displays a successful attendance message and schedules a reset."""
        if isinstance(name, tuple): name = " ".join(str(x) for x in name)

        name = str(name).replace('(','').replace(')','').replace('"','').replace("'",'')

        self.main_label.configure(text=f"{WELCOME_MESSAGE}, {name}", text_color=BLACK_COLOR)

        self.after_id = self.after(1000, self.init_main_screen)

    
    def take_register(self):
        """Builds and displays the registration form for unregistered RFID tags."""
        self.is_registration_active = True
        self.main_label.grid_forget()
        
        self.registration_frame = ctk.CTkFrame(self, fg_color=SECONDARY_COLOR)
        self.registration_frame.grid(row=0, column=0, padx=50, pady=50, sticky="nsew")
        
        self.registration_frame.grid_columnconfigure(0, weight=1)
        self.registration_frame.grid_columnconfigure(1, weight=3)
        self.registration_frame.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(self.registration_frame, text=f"New RFID Registration (RFID: {self.current_rfid_code})", 
                      font=ctk.CTkFont(size=20, weight="bold"), text_color=ACCENT_COLOR).grid(row=0, column=1, pady=(20, 10), sticky="n")

        cancel_button = ctk.CTkButton(
            self.registration_frame, 
            text="❌ İptal", 
            command=self.cancel_registration,
            width=100,
            fg_color="#A00000",
            hover_color="#C00000",
            text_color=WHITE_COLOR
        )
        cancel_button.grid(row=0, column=2, padx=20, pady=20, sticky="ne") 

        
        input_row_frame = ctk.CTkFrame(self.registration_frame, fg_color="transparent")
        input_row_frame.grid(row=1, column=1, padx=10, pady=10, sticky="ew")

        input_row_frame.columnconfigure(0, weight=0)
        input_row_frame.columnconfigure(1, weight=1)
        
        ctk.CTkLabel(input_row_frame, text="Search Name:", text_color=ACCENT_COLOR).grid(row=0, column=0, padx=(10, 5), pady=0, sticky="w")
        
        self.name_search_entry = ctk.CTkEntry(input_row_frame, width=300, fg_color=WHITE_COLOR, text_color=ACCENT_COLOR)
        self.name_search_entry.grid(row=0, column=1, padx=(5, 10), pady=0, sticky="ew")
        
        self.suggestion_listbox = ctk.CTkScrollableFrame(self.registration_frame, label_text="Select or Type Name :", fg_color=WHITE_COLOR)
        self.suggestion_listbox.grid(row=2, column=1, padx=10, pady=10, sticky="nsew")

        self.update_suggestion_list()

        self.name_search_entry.bind('<KeyRelease>', self.debounced_search_callback) 
        
        ctk.CTkButton(self.registration_frame, text="Complete Registration", command=self.complete_registration, 
                      fg_color=ACCENT_COLOR, text_color=WHITE_COLOR, hover_color=LILAC_COLOR).grid(row=3, column=1, pady=20)
        
    def debounced_search_callback(self, event):
        """Delays the search process to prevent lag during fast typing."""
        if self.after_id:
            self.registration_frame.after_cancel(self.after_id)
            
        self.after_id = self.registration_frame.after(200, self.search_name_callback, event)
        
    def search_name_callback(self, event):
        """Updates the suggestion list based on the search entry content."""
        self.update_suggestion_list(self.name_search_entry.get())
        
    def update_suggestion_list(self, search_term=""):
        """Filters and displays unassigned names for registration."""
        for widget in self.suggestion_listbox.winfo_children():
            widget.destroy()

        search_term = search_term.lower().strip()

        all_unassigned_names = [
            name for name, rfid in self.name_cache.items() 
            if rfid is None
        ]

        if not search_term:
            suggestions = all_unassigned_names
        else:
            starts_with = [name for name in all_unassigned_names if name.lower().startswith(search_term)]
            contains = [name for name in all_unassigned_names if search_term in name.lower() and not name.lower().startswith(search_term)]
            suggestions = starts_with + contains

        suggestions.sort()

        if not suggestions and search_term:
            ctk.CTkLabel(self.suggestion_listbox, 
                         text=f"'{search_term}' is new. It will be added.", 
                         text_color="green").pack(pady=5, padx=5, fill='x')
        elif not suggestions and not search_term:
            ctk.CTkLabel(self.suggestion_listbox, 
                         text="Start typing or select from unassigned names.", 
                         text_color=ACCENT_COLOR).pack(pady=5, padx=5, fill='x')

        max_suggestions = 50
        for name in suggestions[:max_suggestions]:
            btn = ctk.CTkButton(self.suggestion_listbox, text=name, 
                                command=lambda n=name: self.select_name_from_list(n),
                                fg_color=SECONDARY_COLOR, text_color=ACCENT_COLOR, 
                                hover_color=LILAC_COLOR)
            btn.pack(pady=2, padx=5, fill='x')

        if len(suggestions) > max_suggestions:
            ctk.CTkLabel(self.suggestion_listbox, 
                         text=f"...and {len(suggestions) - max_suggestions} more results.", 
                         text_color="gray").pack(pady=5, padx=5, fill='x')
            
    def select_name_from_list(self, name):
        """Fills the search entry with the selected name."""
        self.name_search_entry.delete(0, 'end')
        self.name_search_entry.insert(0, name)
        self.update_suggestion_list(name) 

    def complete_registration(self):
        """Finalizes the registration process by saving the new user/RFID combo."""
        name_input = self.name_search_entry.get().strip()
        rfid = self.current_rfid_code
        
        if not name_input or not rfid:
            self.update_screen_error("Error: Name or RFID missing for registration.")
            return

        save_new_register(name_input, rfid) 
        self.name_cache[name_input] = rfid

        zero_to_one(rfid)
        person_name = name_input 

        self.registration_frame.destroy()
        self.main_label.grid(row=0, column=0, padx=20, pady=20)
        self.is_registration_active = False

        if person_name:
            self.update_screen_success(person_name)
        else:
            self.update_screen_error("Registration Successful but failed to finalize.")


# --- MAIN EXECUTION BLOCK ---
if __name__ == "__main__":
    app = RfidApp()
    app.mainloop()