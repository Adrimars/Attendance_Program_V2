import sqlite3
from datetime import datetime
import os
import re

# --- GLOBAL CONFIGURATION ---
DB_FILE_NAME = "rfid_project.db" 
TEXT_FILE_NAME = "name.txt"


# --- DATABASE INITIALIZATION FUNCTIONS ---

def create_db():
    """
    Establishes a connection to the SQLite database file and ensures the 'records' 
    table exists with the core columns: 'name' and 'rfid'.
    
    The 'name' column is set to be UNIQUE and NOT NULL.
    
    NOTE: To force schema changes, the existing .db file must be manually deleted.
    """
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE_NAME)
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS records (
                name TEXT UNIQUE NOT NULL, 
                rfid TEXT
            );
        """)
        conn.commit()
        print(f"Database '{DB_FILE_NAME}' initialized with 'records' table (name UNIQUE).")

    except sqlite3.Error as e:
        print(f"An error occurred during database creation/connection: {e}")
    finally:
        if conn:
            conn.close()

def name_input():
    """
    Reads names from the configured text file (name.txt) and inserts them into 
    the 'records' table with a NULL initial RFID.
    
    Uses INSERT OR IGNORE to prevent adding duplicate names based on the UNIQUE constraint.
    """
    conn = None
    names_to_add = []
    
    try:
        with open(TEXT_FILE_NAME, 'r', encoding='utf-8') as file:
            for line in file:
                stripped_line = line.strip()
                if stripped_line:
                    names_to_add.append(stripped_line)
                    
    except FileNotFoundError:
        print(f"Error: The input file '{TEXT_FILE_NAME}' was not found.")
        return

    try:
        conn = sqlite3.connect(DB_FILE_NAME)
        cursor = conn.cursor()
        
        names_processed = len(names_to_add) 
        new_names_added_count = 0
        
        for name in names_to_add:
            # INSERT OR IGNORE avoids errors if the name already exists due to the UNIQUE constraint
            sql = ''' INSERT OR IGNORE INTO records (name, rfid) 
                      VALUES (?, NULL) '''
            try:
                cursor.execute(sql, (name,))
                if cursor.rowcount > 0:
                    new_names_added_count += 1
            except sqlite3.Error as e:
                print(f"Database error while trying to insert '{name}': {e}")
                
        conn.commit()
        
        print(f"Name input process finished.")
        print(f"Total names found in '{TEXT_FILE_NAME}': {names_processed}") 
        print(f"Successfully added {new_names_added_count} new names to the database.")

    except sqlite3.Error as e:
        print(f"A general database error occurred: {e}")
    finally:
        if conn:
            conn.close()

def print_db_records():
    """
    Retrieves and prints all records from the 'records' table to the terminal, 
    including dynamically added attendance columns (e.g., D_YYYY_MM_DD).
    """
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE_NAME)
        cursor = conn.cursor()

        # 1. Dynamically retrieve all column names
        cursor.execute("PRAGMA table_info(records)")
        column_info = cursor.fetchall()
        column_names = [info[1] for info in column_info]
        
        # 2. Select all records and all columns
        select_sql = f"SELECT {', '.join(column_names)} FROM records"
        cursor.execute(select_sql)
        
        records = cursor.fetchall()
        
        if not records:
            print(f"The 'records' table in '{DB_FILE_NAME}' is empty.")
            return

        # 3. Print the Header Dynamically
        print("\n--- Current RFID Records Database ---")
        
        # Determine column widths for formatting (25 for name, 15 for others)
        header_format_list = [f"{{:<{15 if name != 'name' else 25}}}" for name in column_names]
        header_format = " ".join(header_format_list)

        # Print the column names
        print(header_format.format(*[name.upper() for name in column_names]))
        print("-" * (len(column_names) * 16 + 9)) # Print separator line

        # 4. Print the Data Dynamically
        for record in records:
            display_values = []
            
            for i, value in enumerate(record):
                # Handle NULL (None in Python) values gracefully
                display_value = str(value) if value is not None else "N/A"
                
                # Use the appropriate width for formatting
                width = 15 if column_names[i] != 'name' else 25
                display_values.append(f"{{:<{width}}}".format(display_value))
            
            print(" ".join(display_values))
            
        print("-----------------------------------")
        
    except sqlite3.OperationalError as e:
        print(f"Error: Database operation failed. Did you run create_db() first? ({e})")
    except sqlite3.Error as e:
        print(f"Database error occurred: {e}")
    finally:
        if conn:
            conn.close()


def start_day():
    """
    Dynamically adds a new column to the 'records' table named after the current 
    date (D_YYYY_MM_DD). All existing records are initialized with '0' (Absent).
    
    Returns:
        bool: True on successful column creation, False if it already exists or an error occurs.
    """
    conn = None
    new_column_name = datetime.now().strftime("D_%Y_%m_%d")
    
    try:
        conn = sqlite3.connect(DB_FILE_NAME)
        cursor = conn.cursor()

        # Check if the column already exists
        cursor.execute(f"PRAGMA table_info(records)")
        columns = [column[1] for column in cursor.fetchall()] 
        
        if new_column_name in columns:
            print(f"Error: An attendance column for today ({new_column_name}) already exists. No new column was created.")
            return False # Column already exists, return False

        # Add the new column and set default value to '0'
        alter_sql = f"ALTER TABLE records ADD COLUMN {new_column_name} TEXT DEFAULT '0'"
        cursor.execute(alter_sql)
        
        conn.commit()
        print(f"Success: New attendance column '{new_column_name}' added and initialized to '0' for all existing records.")
        return True # Success

    except sqlite3.OperationalError as e:
        print(f"Error: Database operation failed. Did you run create_db() first? ({e})")
        return False
    except sqlite3.Error as e:
        print(f"Database error occurred: {e}")
        return False
    finally:
        if conn:
            conn.close()


if __name__ == "__main__":
    create_db()
    name_input()
    start_day()
    print_db_records()