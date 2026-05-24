import os
import sqlite3
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, session, g
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SESSION_SECRET", "dev-secret-key-change-in-prod")

DATABASE = os.path.join(os.path.dirname(__file__), "books.db")


def get_db():
    db = getattr(g, "_database", None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db


@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, "_database", None)
    if db is not None:
        db.close()


def init_db():
    with app.app_context():
        db = get_db()
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS books (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                genre TEXT,
                description TEXT,
                available INTEGER NOT NULL DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS reservations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                book_id INTEGER NOT NULL,
                reserved_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                status TEXT NOT NULL DEFAULT 'active',
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (book_id) REFERENCES books(id)
            );
        """)
        # Seed admin account
        existing = db.execute("SELECT id FROM users WHERE role = 'admin'").fetchone()
        if not existing:
            db.execute(
                "INSERT INTO users (username, email, password, role) VALUES (?, ?, ?, ?)",
                ("admin", "admin@library.com", generate_password_hash("admin123"), "admin"),
            )
        # Seed sample books
        count = db.execute("SELECT COUNT(*) FROM books").fetchone()[0]
        if count == 0:
            books = [
                ("The Great Gatsby", "F. Scott Fitzgerald", "Fiction", "A story of the fabulously wealthy Jay Gatsby."),
                ("To Kill a Mockingbird", "Harper Lee", "Fiction", "A classic of modern American literature."),
                ("1984", "George Orwell", "Dystopian", "A chilling prophecy about the future."),
                ("Pride and Prejudice", "Jane Austen", "Romance", "A witty exploration of love and class."),
                ("The Hobbit", "J.R.R. Tolkien", "Fantasy", "The adventure of Bilbo Baggins."),
                ("Dune", "Frank Herbert", "Sci-Fi", "An epic science-fiction saga."),
            ]
            for b in books:
                db.execute(
                    "INSERT INTO books (title, author, genre, description) VALUES (?, ?, ?, ?)", b
                )
        db.commit()


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        if session.get("role") != "admin":
            flash("Admin access required.", "danger")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return decorated


@app.route("/")
def home():
    db = get_db()
    books = db.execute(
        "SELECT * FROM books ORDER BY created_at DESC LIMIT 6"
    ).fetchall()
    total_books = db.execute("SELECT COUNT(*) FROM books").fetchone()[0]
    available_books = db.execute("SELECT COUNT(*) FROM books WHERE available = 1").fetchone()[0]
    total_users = db.execute("SELECT COUNT(*) FROM users WHERE role = 'user'").fetchone()[0]
    return render_template(
        "home.html",
        books=books,
        total_books=total_books,
        available_books=available_books,
        total_users=total_users,
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        if not username or not email or not password:
            flash("All fields are required.", "danger")
            return render_template("register.html")
        if password != confirm:
            flash("Passwords do not match.", "danger")
            return render_template("register.html")
        if len(password) < 6:
            flash("Password must be at least 6 characters.", "danger")
            return render_template("register.html")
        db = get_db()
        existing = db.execute(
            "SELECT id FROM users WHERE username = ? OR email = ?", (username, email)
        ).fetchone()
        if existing:
            flash("Username or email already taken.", "danger")
            return render_template("register.html")
        db.execute(
            "INSERT INTO users (username, email, password, role) VALUES (?, ?, ?, 'user')",
            (username, email, generate_password_hash(password)),
        )
        db.commit()
        flash("Account created! Please log in.", "success")
        return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            flash(f"Welcome back, {user['username']}!", "success")
            if user["role"] == "admin":
                return redirect(url_for("admin_dashboard"))
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "danger")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))


@app.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    books = db.execute("SELECT * FROM books ORDER BY title").fetchall()
    reservations = db.execute(
        """
        SELECT r.*, b.title, b.author, b.genre
        FROM reservations r
        JOIN books b ON r.book_id = b.id
        WHERE r.user_id = ? AND r.status = 'active'
        ORDER BY r.reserved_at DESC
        """,
        (session["user_id"],),
    ).fetchall()
    reserved_ids = {r["book_id"] for r in reservations}
    return render_template("dashboard.html", books=books, reservations=reservations, reserved_ids=reserved_ids)


@app.route("/reserve/<int:book_id>", methods=["POST"])
@login_required
def reserve_book(book_id):
    db = get_db()
    book = db.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
    if not book:
        flash("Book not found.", "danger")
        return redirect(url_for("dashboard"))
    if not book["available"]:
        flash("This book is not available for reservation.", "warning")
        return redirect(url_for("dashboard"))
    existing = db.execute(
        "SELECT id FROM reservations WHERE user_id = ? AND book_id = ? AND status = 'active'",
        (session["user_id"], book_id),
    ).fetchone()
    if existing:
        flash("You have already reserved this book.", "warning")
        return redirect(url_for("dashboard"))
    db.execute(
        "INSERT INTO reservations (user_id, book_id, reserved_at) VALUES (?, ?, ?)",
        (session["user_id"], book_id, datetime.now()),
    )
    db.execute("UPDATE books SET available = 0 WHERE id = ?", (book_id,))
    db.commit()
    flash(f'"{book["title"]}" has been reserved successfully!', "success")
    return redirect(url_for("dashboard"))


@app.route("/cancel/<int:reservation_id>", methods=["POST"])
@login_required
def cancel_reservation(reservation_id):
    db = get_db()
    reservation = db.execute(
        "SELECT * FROM reservations WHERE id = ? AND user_id = ?",
        (reservation_id, session["user_id"]),
    ).fetchone()
    if not reservation:
        flash("Reservation not found.", "danger")
        return redirect(url_for("dashboard"))
    db.execute("UPDATE reservations SET status = 'cancelled' WHERE id = ?", (reservation_id,))
    db.execute("UPDATE books SET available = 1 WHERE id = ?", (reservation["book_id"],))
    db.commit()
    flash("Reservation cancelled.", "info")
    return redirect(url_for("dashboard"))


@app.route("/admin")
@admin_required
def admin_dashboard():
    db = get_db()
    books = db.execute("SELECT * FROM books ORDER BY title").fetchall()
    reservations = db.execute(
        """
        SELECT r.*, u.username, b.title as book_title, b.author
        FROM reservations r
        JOIN users u ON r.user_id = u.id
        JOIN books b ON r.book_id = b.id
        ORDER BY r.reserved_at DESC
        """
    ).fetchall()
    total_users = db.execute("SELECT COUNT(*) FROM users WHERE role = 'user'").fetchone()[0]
    total_reservations = db.execute("SELECT COUNT(*) FROM reservations WHERE status = 'active'").fetchone()[0]
    return render_template(
        "admin.html",
        books=books,
        reservations=reservations,
        total_users=total_users,
        total_reservations=total_reservations,
    )


@app.route("/admin/books/add", methods=["POST"])
@admin_required
def add_book():
    title = request.form.get("title", "").strip()
    author = request.form.get("author", "").strip()
    genre = request.form.get("genre", "").strip()
    description = request.form.get("description", "").strip()
    if not title or not author:
        flash("Title and author are required.", "danger")
        return redirect(url_for("admin_dashboard"))
    db = get_db()
    db.execute(
        "INSERT INTO books (title, author, genre, description) VALUES (?, ?, ?, ?)",
        (title, author, genre, description),
    )
    db.commit()
    flash(f'Book "{title}" added successfully!', "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/books/delete/<int:book_id>", methods=["POST"])
@admin_required
def delete_book(book_id):
    db = get_db()
    book = db.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
    if not book:
        flash("Book not found.", "danger")
        return redirect(url_for("admin_dashboard"))
    db.execute("UPDATE reservations SET status = 'cancelled' WHERE book_id = ? AND status = 'active'", (book_id,))
    db.execute("DELETE FROM books WHERE id = ?", (book_id,))
    db.commit()
    flash(f'Book "{book["title"]}" deleted.', "info")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/reservations/cancel/<int:reservation_id>", methods=["POST"])
@admin_required
def admin_cancel_reservation(reservation_id):
    db = get_db()
    reservation = db.execute("SELECT * FROM reservations WHERE id = ?", (reservation_id,)).fetchone()
    if not reservation:
        flash("Reservation not found.", "danger")
        return redirect(url_for("admin_dashboard"))
    db.execute("UPDATE reservations SET status = 'cancelled' WHERE id = ?", (reservation_id,))
    db.execute("UPDATE books SET available = 1 WHERE id = ?", (reservation["book_id"],))
    db.commit()
    flash("Reservation cancelled by admin.", "info")
    return redirect(url_for("admin_dashboard"))


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 22311))
    app.run(host="0.0.0.0", port=port, debug=False)
