# Roddy Coffee – Windows POS & Café Management System

A Python-based Windows Point of Sale (POS) and café management application built with Streamlit and SQLite.

This project demonstrates how a café can manage billing, orders, menu updates, sales reports, printer settings and Telegram notifications through one local application.

---

## 1. Problem Statement

Managing daily café operations can become difficult when billing, menu management, sales tracking and reporting are handled through separate tools or manual processes.

Some common challenges include:

- Manual billing and order management.
- Difficulty tracking daily and monthly sales.
- Maintaining menu information and updating products.
- Managing previously generated bills and reprints.
- Monitoring sales without accessing the POS computer.
- Maintaining business records for future analysis.

A basic billing interface alone does not address all these operational requirements.

## 2. Our Solution

Roddy Coffee POS brings these operational activities together in a Windows-based application.

The system provides:

- A POS interface for creating orders and generating bills.
- A separate owner dashboard for sales monitoring.
- Menu management with CSV import and preview.
- Business and GST configuration.
- Printer configuration and bill reprinting.
- Telegram-based sales reports and scheduled notifications.
- Local SQLite database storage.

The goal is to demonstrate a practical café management workflow while keeping the application simple to install and operate locally.

## 3. Key Features

### POS Billing and Order Management
- Create customer orders through the POS interface.
- Select menu products and quantities.
- Calculate order totals and applicable GST.
- Generate PDF bills.
- Support takeaway orders.
- Preserve previously generated bills.

### Owner Dashboard
- View sales and order information.
- Monitor business performance.
- Access sales reporting through a separate dashboard interface.

### Menu Management
- Manage menu products.
- Import menu data through CSV files.
- Preview imported data before applying changes.
- Create a database backup during menu import.

### Business Settings
- Configure business name and address.
- Configure GSTIN and tax settings.
- Upload a business logo.

### Printer Management
- Configure printer settings.
- Print test pages.
- Reprint previous bills.

### Telegram Sales Bot
- Daily sales reports.
- Weekly and monthly reports.
- Reports for a selected date.
- Custom date-range reports.
- Payment summaries.
- Top-selling products.
- Scheduled daily sales updates.

Available commands include:

`/today` · `/weekly` · `/monthly` · `/date` · `/range` · `/payments` · `/top`

## 4. What Makes This Implementation Different?

Rather than demonstrating only basic billing, this project brings together several operational features:

| Feature | What it provides |
|---|---|
| Separate POS and owner dashboard | Billing and business monitoring through separate interfaces |
| Bill preservation | Previously generated bills remain available |
| CSV menu import preview | Review menu data before applying changes |
| Database backup during import | An additional safeguard before menu updates |
| Printer management | Printer configuration, testing and reprinting |
| Telegram integration | Sales reports and scheduled notifications |
| Separate DE+BI project | A path from operational data to analytics and business insights |

These features demonstrate a broader application workflow beyond a simple billing screen.

## 5. Application Workflow

```text
             POS Interface
                  |
                  v
           Order Creation
                  |
                  v
          Billing & GST
                  |
                  v
           SQLite Database
             /        \
            /          \
           v            v
    Owner Dashboard   Telegram Bot
           |
           v
     Sales Monitoring
```

The POS application uses a local SQLite database for its operational data.

## 6. Application Screenshots

### POS Billing Interface

Main billing screen for creating orders and selecting menu items.

![POS Billing](docs/images/pos_billing.png)

**PNG filename:** `pos_billing.png`

### Owner Dashboard

Sales and business performance monitoring.

![Owner Dashboard](docs/images/owner_dashboard.png)

**PNG filename:** `owner_dashboard.png`

### Business Settings

Business information, GST configuration and logo settings.

![Business Settings](docs/images/business_settings.png)

**PNG filename:** `business_settings.png`

### Printer Settings

Printer configuration and printing options.

![Printer Settings](docs/images/printer_settings.png)

**PNG filename:** `printer_settings.png`

### Printed Bill

Example of the generated bill layout.

![Printed Bill](docs/images/printed_bill.png)

**PNG filename:** `printed_bill.png`

### Telegram Sales Bot

Telegram integration for sales reporting and notifications.

![Telegram Bot](docs/images/telegram_bot.png)

**PNG filename:** `telegram_bot.png`

### Reference Bill

Reference image demonstrating the generated bill format.

![Reference Bill](docs/images/printed_bill.png)

**PNG filename:** `RC-26-27-0001_reference.png`

---
## 🚀 Live Demo of POS & Owner Dashboard

[Open Cafe POS Management System](https://cafe-pos-management-system.streamlit.app/)

[Owner Dashboard](https://ownerdashboard.streamlit.app/)

---
## 7. Technology Stack

| Technology | Purpose |
|---|---|
| Python | Application development and business logic |
| Streamlit | POS and dashboard interfaces |
| SQLite | Local database |
| SQL | Database operations |
| Pandas | Data processing |
| PDF libraries | Bill generation |
| Excel | Sales exports |
| Telegram Bot API | Sales reports and notifications |
| Git & GitHub | Version control |

## 8. Application URLs

When running locally:

| Application | URL |
|---|---|
| POS Billing | http://localhost:8502 |
| Owner Dashboard | http://localhost:8504 |

Both interfaces are designed for local use on the Windows machine.

## 9. Installation and Setup

### Requirements

- Windows 10 or Windows 11.
- Python 3.11 or later.
- Internet connection for initial dependency installation.

### Step 1: Clone the repository

```bash
git clone https://github.com/shubhamyadav-data/Roddy-Coffee-Windows-POS.git
```

### Step 2: Open the project directory

```bash
cd Roddy-Coffee-Windows-POS
```

### Step 3: Install dependencies

```bash
install.bat
```

### Step 4: Start the POS application

```bash
run_pos.bat
```

### Step 5: Start the owner dashboard

```bash
run_dashboard.bat
```

### Telegram Bot

Configure the Telegram bot credentials in your local `.env` file.

Start the bot separately using:

```bash
run_bot.bat
```

The POS launcher may also start the bot automatically, depending on its configuration.

## 10. GST Configuration

The demonstration application uses the following GST configuration:

| Tax component | Rate |
|---|---:|
| Total GST | 5% |
| CGST | 2.5% |
| SGST | 2.5% |
| Service charge | 0% |

Prices are treated as GST-inclusive in the configured billing workflow.

## 11. Project Structure

```text
Roddy-Coffee-Windows-POS/
│
├── .streamlit/
│   └── config.toml
│
├── docs/
│   ├── images/
│   │   ├── business_settings.png
│   │   ├── owner_dashboard.png
│   │   ├── pos_billing.png
│   │   ├── printed_bill.png
│   │   ├── printer_settings.png
│   │   ├── telegram_bot.png
│   │   └── RC-26-27-0001_reference.png
│   │
│   ├── architecture/
│   └── data_dictionary/
│
├── scripts/
├── tests/
│
├── app_settings.py
├── billing.py
├── bills.py
├── business.py
├── config.py
├── dashboard_app.py
├── db.py
├── excel_export.py
├── menu_admin.py
├── menu_import.py
├── pdf_receipt.py
├── pos_app.py
├── printing.py
├── reports.py
├── settings_ui.py
├── telegram_bot.py
│
├── install.bat
├── run_pos.bat
├── run_dashboard.bat
├── run_bot.bat
├── requirements.txt
└── README.md
```

Local databases, environment secrets, logs and backup files are excluded from the public repository.

---

## 12. Related Project: Roddy Coffee Data Engineering & BI

The Windows POS application focuses on operational activities, while the separate **Roddy Coffee Data Engineering & BI** project focuses on data processing, warehousing and business intelligence.

The DE+BI project demonstrates how operational data can be transformed into structured analytical data and business insights.

### Data Engineering & BI Workflow

```text
Windows POS
     |
     v
SQLite Database
     |
     v
Python Extraction & Validation
     |
     v
Supabase PostgreSQL
     |
     v
SQL Analytics
     |
     v
Power BI Dashboard
```

### Main Areas

- Python-based data extraction and validation.
- PostgreSQL data warehouse using Supabase.
- SQL-based business analytics.
- Data modeling and structured reporting.
- Power BI dashboard design and business metrics.

The two repositories are maintained separately to demonstrate both application development and the data engineering lifecycle.

## Project Name & Disclaimer

**Roddy Coffee** is a fictional/demo project name used exclusively for this portfolio and educational project.

- This project is independently developed for learning, demonstration and portfolio purposes.
- It is not an official product, commercial service or representation of a real business.
- The project name and branding are used only to provide context for the café POS demonstration.
- Screenshots and sample content are provided to demonstrate application functionality.

## Terms & Usage

- This repository is provided for educational and portfolio demonstration purposes.
- You may explore the source code and learn from its implementation.
- Before reusing or modifying the code, review the applicable repository license.
- Do not use included screenshots or branding in a way that implies an official affiliation.
- Do not publish real customer information, credentials, database files or private business records.

---

**Built as an independent learning and portfolio project.**
