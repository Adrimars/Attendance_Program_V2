# RFID Attendance System (CustomTkinter & SQLite)

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

## 📝 Project Overview

This is a full-screen, robust RFID-based attendance tracking system built with Python, CustomTkinter, and SQLite. It is designed primarily for kiosk or dedicated terminal use (e.g., in schools or event registration desks).

The system features a password-protected administrator panel for database management and cloud integration (Google Sheets).

## ✨ Key Features

* **Full-Screen Kiosk Mode:** Designed for dedicated, touch-based terminals.
* **RFID Attendance:** Logs user attendance instantly upon card scan.
* **SQLite Database:** Stores records and dynamic daily attendance columns (D_YYYY_MM_DD).
* **Admin Panel:** Protected via password (Ctrl+P).
* **Cloud Export (Google Sheets API):** Pushes the entire database data to a specified Google Sheet.
* **Manual Management:** Allows manual override of RFID assignments and attendance records.

## 🚀 Getting Started

### Prerequisites

1.  Python 3.x installed.
2.  A virtual environment (`.venv`) is recommended.
3.  A RFID Reader for most efficient usage 

### Installation

1.  **Clone the repository:**
    ```bash
    git clone https://github.com/Adrimars/Attendance_Program_V2
    cd ATTENDANCE_PROGRAM_V2
    ```

2.  **Create and activate a virtual environment:**
    ```bash
    python -m venv .venv
    .\.venv\Scripts\activate  # On Windows
    source .venv/bin/activate  # On macOS/Linux
    ```

3.  **Install the necessary libraries:**
    ```bash
    pip install -r requirements.txt
    ```

### Initial Setup

1.  **Database and Name List:**
    * Create a file named **`name.txt`** containing one user name per line.
    * Run the initial setup functions from `new_db.py` (uncomment the lines in the main block) to populate the initial user list.
    
2.  **Google Sheets Setup :(Optional)**
    * Obtain your **Service Account JSON key** from the Google Cloud Console.
    * Save the key file as **`service_account_credentials.json`** in the project root.
    * Update the **`SPREADSHEET_ID`** constant in `main.py` with your target Google Sheet ID.
    * Share your Google Sheet with the Service Account's email address (Editor permission).

## 💻 Usage

To start the application:

before don't forget to Create a file named "name.txt" and run the "new_db.py"
```bash
python main.py