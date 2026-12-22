# NEXABANK – Smart Digital Banking System

A secure banking web application built using **Python, Flask, and MySQL**. NEXABANK provides customer registration, authentication, account management, deposits, withdrawals, balance tracking, transaction history, analytics, and printable transaction receipts.

> **Disclaimer:** NEXABANK is an educational software project. It is not a licensed banking system, does not connect to payment networks, and does not process real money. Do not use it to hold or manage real customer funds.

## Key Features

- **User Authentication:** Customer registration and secure login.
- **Account Management:** Customer profiles and account balance management.
- **Banking Transactions:** Deposit and withdrawal operations.
- **Transaction History:** Search, filtering, and pagination.
- **Dashboard Analytics:** Overview of account and transaction activity.
- **Printable Receipts:** Generate transaction receipts.
- **Database Security:** Parameterized database operations and restricted application-user privileges.
- **Transaction Integrity:** Database transactions, row locking, and duplicate-submission protection.
- **Currency Formatting:** Indian Rupee (INR) with Indian digit grouping.

## Technologies Used

| Category | Technologies |
|---|---|
| Programming Language | Python |
| Backend Framework | Flask |
| Database | MySQL 8.0.46+ |
| Frontend | HTML, CSS, JavaScript |
| Database Integration | MySQL Connector |
| Testing | Python testing tools |
| Development Environment | Visual Studio Code |

## Project Structure

```text
NEXABANK/
│
├── app/
│   ├── routes/
│   ├── templates/
│   ├── static/
│   ├── __init__.py
│   ├── auth.py
│   ├── db.py
│   └── formatting.py
│
├── database/
│   ├── create_app_user.sql
│   ├── schema.sql
│   ├── setup_local.py
│   └── run_isolated_integration.py
│
├── tests/
│
├── .env.example
├── .gitignore
├── requirements.txt
├── run.py
└── README.md
```

## Requirements

- Python 3.10 or later
- MySQL Server 8.0.46 or later
- Git

## Installation and Setup

### 1. Clone the repository

```bash
git clone https://github.com/Saisiri052005/nexabank.git
cd nexabank
```

### 2. Create and activate a virtual environment

**Windows PowerShell:**

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```powershell
pip install -r requirements.txt
```

### 4. Configure the MySQL database

Start your local MySQL server on port `3306`.

Run the setup helper:

```powershell
python database\setup_local.py
```

The helper securely prompts for the MySQL root password and a new application-user password.

It creates the database and tables using `database/schema.sql`, configures the application database user with restricted privileges, creates the local `.env` file, and verifies the Flask database connection.

The helper stops for review if an existing database, application user, or `.env` file is detected rather than overwriting existing resources.

### 5. Run the application

```powershell
python -m flask --app app run --host 127.0.0.1 --port 5000
```

Open the application in your browser:

http://127.0.0.1:5000

## Database Design and Transaction Handling

The database schema includes customer, account, and transaction tables.

- Account numbers are generated as unique 12-digit values.
- Monetary values use `DECIMAL(15,2)`.
- Transaction amounts are validated as positive, finite values with at most two decimal places.
- Deposits and withdrawals use database transactions and row locking.
- Account balance updates and transaction records are committed together.
- Unique transaction references help prevent duplicate submissions.
- Transaction history supports search, filtering, and pagination.

## Testing

The project includes application and database integration tests.

To run the isolated MySQL integration checks:

```powershell
python database\run_isolated_integration.py
```

The integration runner uses a dedicated test database and synthetic records. It stops if its test database or temporary test user already exists and cleans up the resources it creates.

## Security Considerations

- Passwords are securely hashed.
- CSRF protection is implemented.
- Database operations use parameterized queries.
- Application database privileges are restricted.
- Environment variables and secrets are excluded from version control.
- Transaction operations use database-level consistency protections.

**Production deployment:** The application is configured for local development. A production deployment requires HTTPS, `FLASK_ENV=production`, `SESSION_COOKIE_SECURE=true`, a production WSGI server, secure database configuration, backups, monitoring, and an appropriate security and compliance review. Never commit `.env` or expose database credentials.

## Future Improvements

- Production cloud deployment.
- Enhanced dashboard visualizations.
- Additional account-management features.
- Improved automated testing and monitoring.

## Author

**Durga Sai Sri**

GitHub: https://github.com/Saisiri052005

---

*Developed as a Python Full Stack project to demonstrate backend development, database management, authentication, and secure transaction handling.*