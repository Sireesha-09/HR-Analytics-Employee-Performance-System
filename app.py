import os
from functools import wraps
from datetime import date

import mysql.connector
from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from mysql.connector import Error, IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash


app = Flask(__name__)

SECRET_KEY = os.getenv("HR_SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError("HR_SECRET_KEY environment variable is required.")

app.secret_key = SECRET_KEY


def create_database_connection():
    """Create one consistent MySQL connection for each request."""
    return mysql.connector.connect(
        host=os.getenv("HR_DB_HOST", "localhost"),
        user=os.getenv("HR_DB_USER", "root"),
        password=os.getenv("HR_DB_PASSWORD"),
        database=os.getenv("HR_DB_NAME", "hr_analytics"),
    )


def fetch_all(sql, params=()):
    db = None
    cursor = None
    try:
        db = create_database_connection()
        cursor = db.cursor(dictionary=True)
        cursor.execute(sql, params)
        return cursor.fetchall()
    finally:
        if cursor:
            cursor.close()
        if db and db.is_connected():
            db.close()


def fetch_one(sql, params=()):
    rows = fetch_all(sql, params)
    return rows[0] if rows else None


def execute(sql, params=(), many=False):
    """Run an INSERT, UPDATE, or DELETE and commit it."""
    db = None
    cursor = None
    try:
        db = create_database_connection()
        cursor = db.cursor()
        if many:
            cursor.executemany(sql, params)
        else:
            cursor.execute(sql, params)
        db.commit()
        return cursor.lastrowid
    except Exception:
        if db:
            db.rollback()
        raise
    finally:
        if cursor:
            cursor.close()
        if db and db.is_connected():
            db.close()


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if not session.get("admin_logged_in"):
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped_view


def ensure_admin_user():
    """Create a default admin only when the admin table has no users."""
    db = None
    cursor = None
    try:
        db = create_database_connection()
        cursor = db.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS admin (
                admin_id INT AUTO_INCREMENT PRIMARY KEY,
                username VARCHAR(100) NOT NULL UNIQUE,
                password_hash VARCHAR(255) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cursor.execute("SELECT COUNT(*) FROM admin")
        count = cursor.fetchone()[0]
        if count == 0:
            username = os.getenv("HR_ADMIN_USERNAME")
            password = os.getenv("HR_ADMIN_PASSWORD")

            if not username or not password:
                raise RuntimeError(
                    "HR_ADMIN_USERNAME and HR_ADMIN_PASSWORD are required."
                )

            cursor.execute(
                "INSERT INTO admin (username, password_hash) VALUES (%s, %s)",
                (username, generate_password_hash(password)),
            )
        db.commit()
    except Error:
        # The login page will show the actual connection problem later.
        pass
    finally:
        if cursor:
            cursor.close()
        if db and db.is_connected():
            db.close()


def parse_required(name, label):
    value = request.form.get(name, "").strip()
    if not value:
        raise ValueError(f"{label} is required.")
    return value


@app.context_processor
def inject_current_year():
    return {"current_year": date.today().year}


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_logged_in"):
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        try:
            admin = fetch_one(
                "SELECT * FROM admin WHERE username = %s", (username,)
            )
            if admin and check_password_hash(admin["password_hash"], password):
                session.clear()
                session["admin_logged_in"] = True
                session["admin_username"] = admin["username"]
                return redirect(request.args.get("next") or url_for("dashboard"))
            flash("Invalid username or password.", "danger")
        except Error as error:
            flash(f"Database error: {error}", "danger")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


@app.route("/")
@login_required
def dashboard():
    stats = fetch_one(
        """
        SELECT
            COUNT(*) AS total_employees,
            COALESCE(SUM(status = 'Active'), 0) AS active_employees,
            COALESCE(SUM(status <> 'Active'), 0) AS inactive_employees,
            ROUND(
                COALESCE(SUM(status IN ('Inactive', 'Resigned')) /
                NULLIF(COUNT(*), 0) * 100, 0), 1
            ) AS attrition_rate
        FROM employees
        """
    )
    salary_stats = fetch_one(
        """
        SELECT
            COALESCE(MAX(amount), 0) AS highest_salary,
            COALESCE(AVG(amount), 0) AS average_salary
        FROM salary
        """
    )
    top_performer = fetch_one(
        """
        SELECT e.emp_name, ROUND(AVG(p.rating), 2) AS average_rating
        FROM performance p
        JOIN employees e ON e.emp_id = p.emp_id
        GROUP BY e.emp_id, e.emp_name
        ORDER BY average_rating DESC, e.emp_name
        LIMIT 1
        """
    )
    departments = fetch_all(
        """
        SELECT d.dept_name AS department, COUNT(e.emp_id) AS employee_count
        FROM departments d
        LEFT JOIN employees e ON e.dept_id = d.dept_id
        GROUP BY d.dept_id, d.dept_name
        ORDER BY employee_count DESC, department
        """
    )
    status_counts = fetch_all(
        "SELECT status, COUNT(*) AS total FROM employees GROUP BY status ORDER BY status"
    )
    top_performers = fetch_all(
        """
        SELECT e.emp_id, e.emp_name, e.job_role,
               ROUND(AVG(p.rating), 2) AS average_rating
        FROM performance p
        JOIN employees e ON e.emp_id = p.emp_id
        GROUP BY e.emp_id, e.emp_name, e.job_role
        ORDER BY average_rating DESC, e.emp_name
        LIMIT 5
        """
    )
    return render_template(
        "dashboard.html",
        stats=stats,
        salary_stats=salary_stats,
        top_performer=top_performer,
        departments=departments,
        status_counts=status_counts,
        top_performers=top_performers,
    )


@app.route("/employees")
@login_required
def employees():
    rows = fetch_all(
        """
        SELECT e.*, d.dept_name AS department
        FROM employees e
        LEFT JOIN departments d ON d.dept_id = e.dept_id
        ORDER BY e.emp_id
        """
    )
    return render_template("employees.html", employees=rows)


@app.route("/employees/add", methods=["GET", "POST"])
@login_required
def add_employee():
    departments = fetch_all("SELECT * FROM departments ORDER BY dept_name")
    if request.method == "POST":
        try:
            emp_id = int(parse_required("emp_id", "Employee ID"))
            emp_name = parse_required("emp_name", "Employee name")
            dept_id = int(parse_required("dept_id", "Department"))
            job_role = parse_required("job_role", "Job role")
            hire_date = parse_required("hire_date", "Hire date")
            status = parse_required("status", "Status")
            if status not in ("Active", "Inactive", "Resigned"):
                raise ValueError("Please select a valid employee status.")
            if fetch_one("SELECT emp_id FROM employees WHERE emp_id = %s", (emp_id,)):
                raise ValueError("That Employee ID already exists.")
            if not fetch_one(
                "SELECT dept_id FROM departments WHERE dept_id = %s", (dept_id,)
            ):
                raise ValueError("The selected department does not exist.")
            execute(
                """
                INSERT INTO employees
                    (emp_id, emp_name, dept_id, job_role, hire_date, status)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (emp_id, emp_name, dept_id, job_role, hire_date, status),
            )
            flash("Employee added successfully.", "success")
            return redirect(url_for("employees"))
        except (ValueError, IntegrityError) as error:
            flash(str(error), "danger")
        except Error as error:
            flash(f"Database error: {error}", "danger")
    return render_template("employee_form.html", employee=None, departments=departments)


@app.route("/employees/<int:emp_id>/edit", methods=["GET", "POST"])
@login_required
def edit_employee(emp_id):
    employee = fetch_one("SELECT * FROM employees WHERE emp_id = %s", (emp_id,))
    if not employee:
        flash("Employee not found.", "danger")
        return redirect(url_for("employees"))
    departments = fetch_all("SELECT * FROM departments ORDER BY dept_name")
    if request.method == "POST":
        try:
            emp_name = parse_required("emp_name", "Employee name")
            dept_id = int(parse_required("dept_id", "Department"))
            job_role = parse_required("job_role", "Job role")
            hire_date = parse_required("hire_date", "Hire date")
            status = parse_required("status", "Status")
            if status not in ("Active", "Inactive", "Resigned"):
                raise ValueError("Please select a valid employee status.")
            execute(
                """
                UPDATE employees
                SET emp_name=%s, dept_id=%s, job_role=%s,
                    hire_date=%s, status=%s
                WHERE emp_id=%s
                """,
                (emp_name, dept_id, job_role, hire_date, status, emp_id),
            )
            flash("Employee updated successfully.", "success")
            return redirect(url_for("employees"))
        except (ValueError, IntegrityError) as error:
            flash(str(error), "danger")
        except Error as error:
            flash(f"Database error: {error}", "danger")
    return render_template(
        "employee_form.html", employee=employee, departments=departments
    )


@app.post("/employees/<int:emp_id>/delete")
@login_required
def delete_employee(emp_id):
    db = None
    cursor = None
    try:
        db = create_database_connection()
        cursor = db.cursor()
        # Delete child rows first to avoid MySQL error 1451.
        for table in ("attendance", "performance", "salary"):
            cursor.execute(f"DELETE FROM `{table}` WHERE emp_id = %s", (emp_id,))
        cursor.execute("DELETE FROM employees WHERE emp_id = %s", (emp_id,))
        if cursor.rowcount == 0:
            raise ValueError("Employee not found.")
        db.commit()
        flash("Employee and related records deleted.", "success")
    except (ValueError, Error) as error:
        if db:
            db.rollback()
        flash(f"Could not delete employee: {error}", "danger")
    finally:
        if cursor:
            cursor.close()
        if db and db.is_connected():
            db.close()
    return redirect(url_for("employees"))


@app.route("/employees/<int:emp_id>")
@login_required
def employee_details(emp_id):
    employee = fetch_one(
        """
        SELECT e.*, d.dept_name AS department
        FROM employees e
        LEFT JOIN departments d ON d.dept_id = e.dept_id
        WHERE e.emp_id = %s
        """,
        (emp_id,),
    )
    if not employee:
        flash("Employee not found.", "danger")
        return redirect(url_for("employees"))
    attendance = fetch_all(
        "SELECT * FROM attendance WHERE emp_id = %s ORDER BY `date` DESC", (emp_id,)
    )
    performance = fetch_all(
        "SELECT * FROM performance WHERE emp_id = %s ORDER BY review_date DESC",
        (emp_id,),
    )
    salary = fetch_one("SELECT * FROM salary WHERE emp_id = %s", (emp_id,))
    return render_template(
        "employee_details.html",
        employee=employee,
        attendance=attendance,
        performance=performance,
        salary=salary,
    )


@app.route("/attendance")
@login_required
def attendance():
    summary = fetch_all(
        """
        SELECT e.emp_id, e.emp_name,
               COALESCE(SUM(a.status = 'Present'), 0) AS present_days,
               COALESCE(SUM(a.status = 'Absent'), 0) AS absent_days,
               ROUND(
                   COALESCE(SUM(a.status = 'Present') /
                   NULLIF(COUNT(a.att_id), 0) * 100, 0), 1
               ) AS attendance_percentage
        FROM employees e
        LEFT JOIN attendance a ON a.emp_id = e.emp_id
        GROUP BY e.emp_id, e.emp_name
        ORDER BY attendance_percentage DESC, e.emp_name
        """
    )
    records = fetch_all(
        """
        SELECT a.*, e.emp_name
        FROM attendance a
        JOIN employees e ON e.emp_id = a.emp_id
        ORDER BY a.`date` DESC, e.emp_name
        """
    )
    return render_template("attendance.html", summary=summary, records=records)


@app.route("/attendance/add", methods=["GET", "POST"])
@login_required
def add_attendance():
    employees_list = fetch_all(
        "SELECT emp_id, emp_name FROM employees ORDER BY emp_name"
    )
    if request.method == "POST":
        try:
            emp_id = int(parse_required("emp_id", "Employee"))
            attendance_date = parse_required("date", "Date")
            status = parse_required("status", "Attendance status")
            if status not in ("Present", "Absent"):
                raise ValueError("Please select Present or Absent.")
            if not fetch_one("SELECT emp_id FROM employees WHERE emp_id=%s", (emp_id,)):
                raise ValueError("The selected employee does not exist.")
            execute(
                "INSERT INTO attendance (emp_id, `date`, status) VALUES (%s, %s, %s)",
                (emp_id, attendance_date, status),
            )
            flash("Attendance record added.", "success")
            return redirect(url_for("attendance"))
        except (ValueError, IntegrityError) as error:
            flash(str(error), "danger")
        except Error as error:
            flash(f"Database error: {error}", "danger")
    return render_template("attendance_form.html", employees=employees_list)


@app.route("/performance")
@login_required
def performance():
    rankings = fetch_all(
        """
        SELECT e.emp_id, e.emp_name, e.job_role,
               ROUND(AVG(p.rating), 2) AS average_rating,
               COUNT(p.perf_id) AS review_count
        FROM employees e
        LEFT JOIN performance p ON p.emp_id = e.emp_id
        GROUP BY e.emp_id, e.emp_name, e.job_role
        ORDER BY average_rating DESC, e.emp_name
        """
    )
    records = fetch_all(
        """
        SELECT p.*, e.emp_name
        FROM performance p
        JOIN employees e ON e.emp_id = p.emp_id
        ORDER BY p.review_date DESC, e.emp_name
        """
    )
    return render_template("performance.html", rankings=rankings, records=records)


@app.route("/performance/add", methods=["GET", "POST"])
@login_required
def add_performance():
    employees_list = fetch_all(
        "SELECT emp_id, emp_name FROM employees ORDER BY emp_name"
    )
    if request.method == "POST":
        try:
            emp_id = int(parse_required("emp_id", "Employee"))
            rating = float(parse_required("rating", "Rating"))
            review_date = parse_required("review_date", "Review date")
            if rating < 1 or rating > 5:
                raise ValueError("Rating must be between 1 and 5.")
            execute(
                """
                INSERT INTO performance (emp_id, rating, review_date)
                VALUES (%s, %s, %s)
                """,
                (emp_id, rating, review_date),
            )
            flash("Performance review added.", "success")
            return redirect(url_for("performance"))
        except (ValueError, IntegrityError) as error:
            flash(str(error), "danger")
        except Error as error:
            flash(f"Database error: {error}", "danger")
    return render_template("performance_form.html", employees=employees_list)


@app.route("/salary")
@login_required
def salary():
    rows = fetch_all(
        """
        SELECT s.sal_id, s.emp_id, s.amount, e.emp_name,
               d.dept_name AS department
        FROM salary s
        JOIN employees e ON e.emp_id = s.emp_id
        LEFT JOIN departments d ON d.dept_id = e.dept_id
        ORDER BY s.amount DESC
        """
    )
    stats = fetch_one(
        """
        SELECT COALESCE(MAX(amount), 0) AS highest,
               COALESCE(MIN(amount), 0) AS lowest,
               COALESCE(AVG(amount), 0) AS average
        FROM salary
        """
    )
    department_salary = fetch_all(
        """
        SELECT d.dept_name AS department, ROUND(AVG(s.amount), 2) AS average_salary
        FROM salary s
        JOIN employees e ON e.emp_id = s.emp_id
        JOIN departments d ON d.dept_id = e.dept_id
        GROUP BY d.dept_id, d.dept_name
        ORDER BY average_salary DESC
        """
    )
    return render_template(
        "salary.html",
        salaries=rows,
        stats=stats,
        department_salary=department_salary,
    )


@app.route("/salary/add", methods=["GET", "POST"])
@login_required
def add_salary():
    employees_list = fetch_all(
        """
        SELECT e.emp_id, e.emp_name
        FROM employees e
        ORDER BY e.emp_name
        """
    )
    if request.method == "POST":
        try:
            emp_id = int(parse_required("emp_id", "Employee"))
            amount = float(parse_required("amount", "Salary"))
            if amount < 0:
                raise ValueError("Salary cannot be negative.")
            execute(
                """
                INSERT INTO salary (emp_id, amount)
                VALUES (%s, %s)
                ON DUPLICATE KEY UPDATE amount = VALUES(amount)
                """,
                (emp_id, amount),
            )
            flash("Salary saved successfully.", "success")
            return redirect(url_for("salary"))
        except (ValueError, IntegrityError) as error:
            flash(str(error), "danger")
        except Error as error:
            flash(f"Database error: {error}", "danger")
    return render_template("salary_form.html", employees=employees_list)


@app.route("/search")
@login_required
def search():
    term = request.args.get("term", "").strip()
    status = request.args.get("status", "").strip()
    department = request.args.get("department", "").strip()
    params = []
    filters = []
    if term:
        filters.append(
            "(CAST(e.emp_id AS CHAR) LIKE %s OR e.emp_name LIKE %s OR "
            "e.job_role LIKE %s)"
        )
        wildcard = f"%{term}%"
        params.extend([wildcard, wildcard, wildcard])
    if status:
        filters.append("e.status = %s")
        params.append(status)
    if department:
        filters.append("d.dept_id = %s")
        params.append(department)
    where = f"WHERE {' AND '.join(filters)}" if filters else ""
    results = fetch_all(
        f"""
        SELECT e.*, d.dept_name AS department
        FROM employees e
        LEFT JOIN departments d ON d.dept_id = e.dept_id
        {where}
        ORDER BY e.emp_id
        """,
        tuple(params),
    )
    departments = fetch_all("SELECT * FROM departments ORDER BY dept_name")
    return render_template(
        "search.html",
        results=results,
        departments=departments,
        term=term,
        status=status,
        selected_department=department,
    )


@app.route("/analytics")
@login_required
def analytics():
    by_department = fetch_all(
        """
        SELECT d.dept_name AS label, COUNT(e.emp_id) AS value
        FROM departments d
        LEFT JOIN employees e ON e.dept_id = d.dept_id
        GROUP BY d.dept_id, d.dept_name
        ORDER BY d.dept_name
        """
    )
    by_status = fetch_all(
        "SELECT status AS label, COUNT(*) AS value FROM employees GROUP BY status"
    )
    attendance_data = fetch_all(
        """
        SELECT e.emp_name AS label,
               ROUND(COALESCE(SUM(a.status='Present') /
               NULLIF(COUNT(a.att_id), 0) * 100, 0), 1) AS value
        FROM employees e
        LEFT JOIN attendance a ON a.emp_id = e.emp_id
        GROUP BY e.emp_id, e.emp_name
        ORDER BY value DESC
        LIMIT 10
        """
    )
    performance_data = fetch_all(
        """
        SELECT e.emp_name AS label, ROUND(AVG(p.rating), 2) AS value
        FROM performance p
        JOIN employees e ON e.emp_id = p.emp_id
        GROUP BY e.emp_id, e.emp_name
        ORDER BY value DESC
        LIMIT 10
        """
    )
    salary_data = fetch_all(
        """
        SELECT d.dept_name AS label, ROUND(AVG(s.amount), 2) AS value
        FROM salary s
        JOIN employees e ON e.emp_id = s.emp_id
        JOIN departments d ON d.dept_id = e.dept_id
        GROUP BY d.dept_id, d.dept_name
        ORDER BY d.dept_name
        """
    )
    return render_template(
        "analytics.html",
        by_department=by_department,
        by_status=by_status,
        attendance_data=attendance_data,
        performance_data=performance_data,
        salary_data=salary_data,
    )


@app.errorhandler(404)
def not_found(error):
    return render_template(
        "error.html", code=404, message="The page you requested was not found."
    ), 404


@app.errorhandler(500)
def server_error(error):
    return render_template(
        "error.html",
        code=500,
        message="Something went wrong. Check the terminal for the technical error.",
    ), 500


if __name__ == "__main__":
    try:
        ensure_admin_user()
    except Exception:
        pass
    app.run(debug=True)
