# NEXABANK – Smart Digital Banking System

A Flask and MySQL banking application starter with account registration, authenticated customer pages, deposits, withdrawals, balance checks, transaction history, analytics, profile management, and printable receipts.

> **Important:** This is a software starter, not a licensed or production banking system. It does not connect to payment rails or move real money. Do not use it to hold or process customer funds.

## Requirements

- Python 3.10+
- MySQL Server 8.0.46 or newer

## Setup

1. Create a virtual environment and install dependencies:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. Start the local MySQL service on port `3306`, then run:

   ```powershell
   .\.venv\Scripts\python.exe database\setup_local.py
   ```

   The helper prompts for the MySQL root password and a new application-user password without echoing either value. It checks for an existing `nexabank` database, application user, or `.env` and stops for review instead of overwriting them. On a clean setup, it creates the database and tables from `database/schema.sql`, grants the app user only `SELECT`, `INSERT`, `UPDATE`, and `DELETE` on `nexabank`, creates `.env`, and verifies a Flask connection.

3. Optionally run the isolated MySQL end-to-end checks:

   ```powershell
   .\.venv\Scripts\python.exe database\run_isolated_integration.py
   ```

   The runner asks for the root password through a hidden prompt, stops if its dedicated test database or temporary test user already exists, and uses synthetic records only in that isolated database. It removes the test database and temporary user afterward; it does not change `nexabank` or `.env`.

4. Start the development server:

   ```powershell
   .\.venv\Scripts\python.exe -m flask --app app run --host 127.0.0.1 --port 5000
   ```

   Open `http://127.0.0.1:5000`.

The local setup helper sets `FLASK_ENV=development` and `SESSION_COOKIE_SECURE=false` for local HTTP only. The app defaults the secure-cookie setting to `true` and refuses `false` unless the environment is explicitly development. For any HTTPS deployment, set `FLASK_ENV=production` and `SESSION_COOKIE_SECURE=true`; never commit `.env` or use the Flask debug server in production. Use a production WSGI server, database backups, monitoring, and an appropriately reviewed security and compliance program.

Registration returns the same generic sign-in notice for successful and duplicate-email submissions to avoid revealing whether an address is registered. Customers sign in after submitting the registration form.

## Database

`database/schema.sql` creates the customer, account, and transaction tables. Account numbers are generated as unique 12-digit values and protected by a MySQL unique constraint. Deposits and withdrawals lock the customer account row and update the balance and transaction ledger in one database transaction. A per-form token is stored as the unique transaction reference to make repeated submissions idempotent.

Balances use `DECIMAL(15,2)` and all transaction amounts are validated as positive, finite amounts with at most two decimal places. Values are presented in Indian Rupees (INR) with Indian digit grouping; stored values and calculations are unchanged. Transaction history supports search, type/date filtering, and pagination.
