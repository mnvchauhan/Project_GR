from flask import Flask, render_template, request, redirect, session, Response
import pymysql
from datetime import datetime
import pytz
import os
import requests
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# ------------------ APP CONFIG ------------------
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "CHANGE_THIS_SECRET_KEY")

ist = pytz.timezone("Asia/Kolkata")

# ------------------ ADMIN LOGIN ------------------
ADMIN_ID = "gx@alpharesearchsurvey.in"
ADMIN_PWD = "alpha@gx72"

# ------------------ DB CONNECTION ------------------
def getConnection():
    try:
        return pymysql.connect(
            host=os.environ.get("DB_HOST", "localhost"),
            user=os.environ.get("DB_USER"),
            password=os.environ.get("DB_PASSWORD"),
            database=os.environ.get("DB_NAME"),
            cursorclass=pymysql.cursors.DictCursor
        )
    except KeyError as e:
        print(f"Error: Environment variable {e} not set.")
        raise
    except pymysql.err.OperationalError as e:
        print(f"Error connecting to DB: {e}")
        raise

# ------------------ INIT DB ------------------
def init_db():
    try:
        conn = getConnection()
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INT AUTO_INCREMENT PRIMARY KEY,
                date DATE,
                time TIME,
                ip VARCHAR(45),
                country VARCHAR(50),
                pId VARCHAR(50),
                uId VARCHAR(50),
                status VARCHAR(20)
            )
        """)
        conn.commit()
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Failed to initialize database: {e}")

# ------------------ IP + COUNTRY ------------------
def get_client_ip():
    if request.headers.get("X-Forwarded-For"):
        return request.headers.get("X-Forwarded-For").split(",")[0].strip()
    return request.remote_addr or "Unknown"

def get_country(ip):
    if ip.startswith(("127.", "192.168.", "10.")):
        return "Local"
    try:
        r = requests.get(f"https://ipinfo.io/{ip}/json", timeout=3)
        return r.json().get("country", "Unknown")
    except:
        return "Unknown"

# ------------------ LOGIN ------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        if request.form["username"] == ADMIN_ID and request.form["password"] == ADMIN_PWD:
            session["admin"] = True
            return redirect("/dashboard")
        else:
            error = "Invalid ID or Password"
    return render_template("login.html", error=error)

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

# ------------------ DASHBOARD ------------------
@app.route("/dashboard")
def dashboard():
    if not session.get("admin"):
        return redirect("/login")

    status = request.args.get("status")
    date = request.args.get("date")

    query = """
        SELECT *
        FROM users
        WHERE 1=1
    """
    params = []

    if status:
        query += " AND status=%s"
        params.append(status)

    if date:
        query += " AND date=%s"
        params.append(date)

    query += """
        GROUP BY date, pId, uId, status
        ORDER BY id DESC
    """

    try:
        conn = getConnection()
        cur = conn.cursor()
        cur.execute(query, params)
        rows = cur.fetchall()
        cur.close()
        conn.close()
        return render_template("dashboard.html", rows=rows)
    except Exception as e:
        return f"Database Error: {e}", 500

# ------------------ BULK DELETE ------------------
@app.route("/delete-selected", methods=["POST"])
def delete_selected():
    if not session.get("admin"):
        return redirect("/login")

    ids = request.form.getlist("delete_ids")

    if ids:
        ids = list(map(int, ids))   # safety
        placeholders = ",".join(["%s"] * len(ids))
        query = f"DELETE FROM users WHERE id IN ({placeholders})"

        try:
            conn = getConnection()
            cur = conn.cursor()
            cur.execute(query, ids)
            conn.commit()
            cur.close()
            conn.close()
        except Exception as e:
            return f"Delete Error: {e}", 500

    return redirect("/dashboard")


# ------------------ CSV DOWNLOAD ------------------
@app.route("/download-csv")
def download_csv():
    if not session.get("admin"):
        return redirect("/login")

    try:
        conn = getConnection()
        cur = conn.cursor()
        cur.execute("""
            SELECT date,time,ip,country,pId,uId,status
            FROM users
            GROUP BY date,pId,uId,status
            ORDER BY id DESC
        """)
        rows = cur.fetchall()
        cur.close()
        conn.close()

        def generate():
            yield "Date,Time,IP,Country,PID,UID,Status\n"
            for r in rows:
                yield f"{r['date']},{r['time']},{r['ip']},{r['country']},{r['pId']},{r['uId']},{r['status']}\n"

        return Response(
            generate(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=survey_data.csv"}
        )
    except Exception as e:
        return f"Download Error: {e}", 500

# ------------------ SURVEY CALLBACK ------------------
@app.route("/ending")
def ending():
    pid = request.args.get("pid")
    uid = request.args.get("uid")
    st = request.args.get("st")

    status_map = {
        "111": "Completed",
        "222": "Terminated",
        "333": "Quota Full"
    }
    status = status_map.get(st, "Unknown")

    now = datetime.now(ist)
    date = now.strftime("%Y-%m-%d")
    time = now.strftime("%H:%M:%S")

    ip = get_client_ip()
    country = get_country(ip)

    try:
        conn = getConnection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO users (date,time,ip,country,pId,uId,status)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
        """, (date, time, ip, country, pid, uid, status))
        conn.commit()
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Error saving survey callback: {e}")

    return render_template(
        "index.html",
        pid=pid,
        uid=uid,
        status=status,
        date=date,
        time=time,
        ip=ip,
        country=country
    )

# ------------------ ROOT ------------------
@app.route("/")
def home():
    return render_template("home.html")


# ------------------ INIT DB (Passenger Safe) ------------------
if __name__ == "__main__":
    with app.app_context():
        init_db()
    app.run(debug=True, port=5002)
else:
    with app.app_context():
        init_db()

