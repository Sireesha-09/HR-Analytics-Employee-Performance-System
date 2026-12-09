# HR Analytics & Employee Performance System

A web-based HR analytics application developed using Python, Flask, and MySQL to manage employee information and analyze organizational data.

## Features

- Employee management
- Department management
- Attendance tracking and analysis
- Employee performance monitoring
- Salary analysis
- Employee records and reporting
- Admin authentication with password hashing
- MySQL database integration

## Technologies Used

- **Backend:** Python, Flask
- **Database:** MySQL
- **Frontend:** HTML, CSS, JavaScript
- **Database Connector:** MySQL Connector/Python

## Project Structure

```text
HR_Analytics_App/
├── database/
├── static/
├── templates/
├── app.py
├── requirements.txt
├── README.md
└── .gitignore
```

## Installation and Setup

### 1. Clone the repository

```bash
git clone YOUR_GITHUB_REPOSITORY_URL
cd HR_Analytics_App
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment variables

Set the following environment variables before running the application:

```text
HR_DB_HOST=localhost
HR_DB_USER=root
HR_DB_PASSWORD=your_mysql_password
HR_DB_NAME=hr_analytics
HR_SECRET_KEY=your_random_secret_key
HR_ADMIN_USERNAME=your_admin_username
HR_ADMIN_PASSWORD=your_strong_admin_password
```

Never upload actual passwords or secret keys to GitHub.

### 4. Configure the MySQL database

Create the database named `hr_analytics` and configure the required tables.

Run the admin table SQL script if required:

```bash
mysql -u root -p hr_analytics < database/admin.sql
```

The application also creates the admin table automatically when it starts.

### 5. Run the application

```bash
python app.py
```

Open your browser:

```text
http://127.0.0.1:5000
```

## Database Tables

The application expects the following tables:

- `departments`
- `employees`
- `attendance`
- `performance`
- `salary`
- `admin`

## Purpose

The project demonstrates how web technologies and relational databases can be used to organize HR information and support employee performance and workforce analysis.