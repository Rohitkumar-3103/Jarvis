# ==========================================================================
# J.A.R.V.I.S. 3.2.0 - Credentials, Biometrics & Hybrid MongoDB Authentication
# ==========================================================================
from flask import Blueprint, request, jsonify, current_app
import cv2
import base64
import numpy as np
import json
import os
import re
import hashlib
import random
import smtplib
import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from werkzeug.security import generate_password_hash, check_password_hash
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    import certifi
    CA_FILE = certifi.where()
except ImportError:
    CA_FILE = None

try:
    from pymongo import MongoClient
except ImportError:
    MongoClient = None

auth_api = Blueprint('auth_api', __name__)

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'data', 'users.json')
try:
    FACE_CASCADE = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml') if hasattr(cv2, 'CascadeClassifier') and hasattr(cv2, 'data') else None
except Exception:
    FACE_CASCADE = None

# Memory cache for pending OTPs: {identifier_or_username: {"otp": "123456", "user_data": {...}}}
pending_sessions = {}

_cached_mongo_client = None
_cached_mongo_uri = None

def get_mongo_collection():
    global _cached_mongo_client, _cached_mongo_uri
    if MongoClient is None:
        return None
    try:
        mongo_uri = os.getenv("MONGO_URI", "").strip()
        if not mongo_uri:
            return None
            
        if _cached_mongo_client is not None and _cached_mongo_uri == mongo_uri:
            try:
                db_name = os.getenv("MONGO_DB_NAME", "ManualAuth")
                return _cached_mongo_client[db_name]["users"]
            except Exception:
                _cached_mongo_client = None

        kwargs = {"serverSelectionTimeoutMS": 4000, "maxPoolSize": 20}
        if CA_FILE and ("mongodb+srv://" in mongo_uri or "ssl=true" in mongo_uri.lower() or "tls=true" in mongo_uri.lower()):
            kwargs["tlsCAFile"] = CA_FILE

        client = MongoClient(mongo_uri, **kwargs)
        client.admin.command('ping') # Lightweight ping check
        _cached_mongo_client = client
        _cached_mongo_uri = mongo_uri
        
        db_name = os.getenv("MONGO_DB_NAME", "ManualAuth")
        db = client[db_name]
        return db["users"]
    except Exception as e:
        print(f"[-] MongoDB connection unavailable, falling back to local users.json: {str(e)}")
        return None

def verify_password(stored_val, candidate_password):
    if not stored_val or not candidate_password:
        return False
    # 1. Try Werkzeug password hash check
    try:
        if check_password_hash(stored_val, candidate_password):
            return True
    except Exception:
        pass
    # 2. Try SHA-256 hex digest
    try:
        sha_hash = hashlib.sha256(candidate_password.encode('utf-8')).hexdigest()
        if stored_val == sha_hash:
            return True
    except Exception:
        pass
    # 3. Plaintext fallback
    return str(stored_val) == str(candidate_password)

def get_users_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    if not os.path.exists(DB_PATH):
        admin_pass_hash = generate_password_hash("3000")
        default_db = {
            "users": {
                "ironman": {
                    "username": "ironman",
                    "password": admin_pass_hash,
                    "password_hash": admin_pass_hash,
                    "fullname": "Tony Stark",
                    "email": "tony@starkindustries.com",
                    "phone": "+1234567890",
                    "role": "Primary User // Administrator",
                    "avatar": "assets/images/avatar.png"
                }
            }
        }
        with open(DB_PATH, 'w', encoding='utf-8') as f:
            json.dump(default_db, f, indent=4)
        return default_db
    try:
        with open(DB_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {"users": {}}

def is_testing_mode():
    try:
        from flask import has_app_context, current_app
        if has_app_context():
            return current_app.config.get('TESTING', False)
    except Exception:
        pass
    return os.getenv('TESTING', 'False').lower() in ('true', '1')

def save_users_db(db):
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with open(DB_PATH, 'w', encoding='utf-8') as f:
        json.dump(db, f, indent=4)

def _find_local_user(db, identifier):
    """Find a user record in users.json by username key or email (case-insensitive)."""
    ident = (identifier or "").strip().lower()
    if not ident:
        return None, None
    users = db.get('users', {})
    if ident in users:
        return ident, users[ident]
    for key, udata in users.items():
        if str(key).strip().lower() == ident:
            return key, udata
        if str(udata.get('username', '')).strip().lower() == ident:
            return key, udata
        if str(udata.get('email', '')).strip().lower() == ident:
            return key, udata
    return None, None

def send_email_otp(target_email, otp_code):
    if is_testing_mode():
        print(f"\n[TESTING MODE] Simulated Email OTP to {target_email}: {otp_code}")
        return True
        
    smtp_email = os.getenv("SMTP_EMAIL", "")
    smtp_pass = os.getenv("SMTP_PASSWORD", "")
    if not smtp_email or not smtp_pass or "your-gmail" in smtp_email:
        print("\n" + "="*50)
        print(f" [SIMULATED EMAIL DESTINATION: {target_email}]")
        print(f"  >>> J.A.R.V.I.S. SECURITY KEY: {otp_code} <<<")
        print("="*50 + "\n")
        return False
    try:
        msg = MIMEMultipart()
        msg['From'] = smtp_email
        msg['To'] = target_email
        msg['Subject'] = "J.A.R.V.I.S. Secure Verification OTP"
        
        body = f"""
======================================================
     J.A.R.V.I.S. OS - SECURITY VECTOR VERIFICATION
======================================================
Sir,

An access request has been received on the main console.
Please input the following One-Time Password (OTP) to authenticate:

👉  {otp_code}

This verification token expires in 5 minutes.

Respectfully,
J.A.R.V.I.S. Terminal Security
======================================================
"""
        msg.attach(MIMEText(body, 'plain'))
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=8) as server:
            server.starttls()
            server.login(smtp_email, smtp_pass)
            server.sendmail(smtp_email, target_email, msg.as_string())
        print(f"[+] Real Gmail SMTP OTP sent successfully to {target_email}")
        return True
    except Exception as e:
        print(f"[-] Failed to send SMTP Gmail OTP: {str(e)}")
        return False

def send_sms_otp(target_phone, otp_code):
    if is_testing_mode():
        print(f"\n[TESTING MODE] Simulated SMS OTP to {target_phone}: {otp_code}")
        return True
        
    sid = os.getenv("TWILIO_ACCOUNT_SID", "")
    token = os.getenv("TWILIO_AUTH_TOKEN", "")
    from_phone = os.getenv("TWILIO_PHONE_NUMBER", "")
    if not sid or not token or not from_phone or "your-twilio" in sid:
        print("\n" + "="*50)
        print(f" [SIMULATED SMS DESTINATION: {target_phone}]")
        print(f"  >>> J.A.R.V.I.S. SECURITY KEY: {otp_code} <<<")
        print("="*50 + "\n")
        return False
    try:
        from twilio.rest import Client
        client = Client(sid, token)
        client.messages.create(
            body=f"J.A.R.V.I.S. Security Key: {otp_code}. Clearance LEVEL 4.",
            from_=from_phone,
            to=target_phone
        )
        print(f"[+] Real Twilio SMS OTP sent successfully to {target_phone}")
        return True
    except Exception as e:
        print(f"[-] Failed to send Twilio SMS OTP: {str(e)}")
        return False

@auth_api.route('/api/auth/send-otp', methods=['POST'])
def send_otp_endpoint():
    try:
        data = request.get_json() or {}
        identifier = (data.get('identifier') or data.get('username') or data.get('email') or '').strip().lower()
        channel = data.get('channel', 'email')

        if not identifier:
            return jsonify({"status": "error", "message": "Identifier required to dispatch OTP."}), 400

        otp_code = f"{random.randint(100000, 999999)}"
        
        # Save or update pending session
        if identifier in pending_sessions:
            pending_sessions[identifier]["otp"] = otp_code
        else:
            pending_sessions[identifier] = {
                "otp": otp_code,
                "action": "verify",
                "user_data": {
                    "username": identifier.split('@')[0],
                    "email": identifier if '@' in identifier else f"{identifier}@starkindustries.com",
                    "fullname": identifier.split('@')[0].upper(),
                    "role": "Terminal User",
                    "avatar": "assets/images/avatar.png"
                }
            }

        if channel == 'phone' or identifier.startswith('+'):
            send_sms_otp(identifier, otp_code)
        else:
            send_email_otp(identifier, otp_code)

        return jsonify({
            "status": "success",
            "success": True,
            "message": f"Security OTP dispatched to {identifier}.",
            "identifier": identifier,
            "otp_code": otp_code
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@auth_api.route('/api/auth/register', methods=['POST'])
def register_user():
    try:
        data = request.get_json() or {}
        required = ('username', 'password', 'fullname', 'email', 'phone')
        if not all(k in data for k in required):
            return jsonify({"status": "error", "message": "Missing credentials profile metadata."}), 400

        username = data['username'].strip().lower()
        password = data['password']
        fullname = data['fullname'].strip()
        email = data['email'].strip().lower()
        phone = data['phone'].strip()
        avatar = data.get('avatar', 'assets/images/avatar.png')

        if len(username) < 3:
            return jsonify({"status": "error", "message": "Username must be at least 3 characters."}), 400
        if len(password) < 4:
            return jsonify({"status": "error", "message": "Security vector password must be at least 4 characters."}), 400

        # Check duplicate username/email in active database
        mongo_col = get_mongo_collection()
        if mongo_col is not None:
            if mongo_col.find_one({"username": {"$regex": f"^{re.escape(username)}$", "$options": "i"}}):
                return jsonify({"status": "error", "message": "User identifier already registered in MongoDB."}), 400
            if mongo_col.find_one({"email": {"$regex": f"^{re.escape(email)}$", "$options": "i"}}):
                return jsonify({"status": "error", "message": "Email address already registered in MongoDB."}), 400
        else:
            db = get_users_db()
            existing_key, _ = _find_local_user(db, username)
            if existing_key:
                return jsonify({"status": "error", "message": "User identifier already registered in local cache."}), 400
            existing_email_key, _ = _find_local_user(db, email)
            if existing_email_key:
                return jsonify({"status": "error", "message": "Email address already registered in local cache."}), 400

        # Generate 6-digit OTP
        otp_code = f"{random.randint(100000, 999999)}"

        session_obj = {
            "otp": otp_code,
            "action": "register",
            "user_data": {
                "username": username,
                "password": password,
                "password_hash": generate_password_hash(password),
                "password_raw": password,
                "fullname": fullname,
                "email": email,
                "phone": phone,
                "role": "Terminal User",
                "avatar": avatar
            }
        }

        # Cache pending registration by username and email
        pending_sessions[username] = session_obj
        pending_sessions[email.lower()] = session_obj
        if phone:
            pending_sessions[phone] = session_obj

        # Dispatch OTPs
        send_email_otp(email, otp_code)
        send_sms_otp(phone, otp_code)

        return jsonify({
            "status": "otp_required",
            "success": True,
            "message": "Security One-Time Password (OTP) dispatched.",
            "username": username,
            "email": email,
            "phone": phone,
            "otp_code": otp_code
        })

    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@auth_api.route('/api/auth/login', methods=['POST'])
def login_user():
    try:
        data = request.get_json() or {}
        username_raw = data.get('username') or data.get('email', '')
        password = data.get('password', '')

        if not username_raw or not password:
            return jsonify({"status": "error", "message": "Username and password security parameters required."}), 400

        username = username_raw.strip().lower()
        user_found = False
        user_fullname = username
        user_email = "tony@starkindustries.com"
        user_phone = "+1234567890"
        user_role = "Terminal User"
        user_avatar = "assets/images/avatar.png"

        # 1. Query MongoDB first if active (case-insensitive username or email)
        mongo_col = get_mongo_collection()
        if mongo_col is not None:
            mongo_user = mongo_col.find_one({
                "$or": [
                    {"email": {"$regex": f"^{re.escape(username)}$", "$options": "i"}},
                    {"username": {"$regex": f"^{re.escape(username)}$", "$options": "i"}}
                ]
            })
            if mongo_user:
                stored_pass = mongo_user.get("password_hash") or mongo_user.get("password") or ""
                if verify_password(stored_pass, password):
                    user_found = True
                    user_fullname = mongo_user.get("fullname") or mongo_user.get("username", username).upper()
                    user_email = mongo_user.get("email", "")
                    user_phone = mongo_user.get("phone", "+1234567890")
                    username = mongo_user.get("username", username)
                    user_role = "Terminal User"
                    user_avatar = mongo_user.get("avatar", "assets/images/avatar.png")
                else:
                    return jsonify({"status": "denied", "message": "Security vector mismatch. Access denied."}), 401

        # 2. Fallback to local users.json (matches username OR email)
        if not user_found:
            db = get_users_db()
            matched_key, user = _find_local_user(db, username)
            if user:
                stored_pass = user.get('password_hash') or user.get('password') or ""
                if verify_password(stored_pass, password):
                    user_found = True
                    username = user.get('username', matched_key)
                    user_fullname = user.get('fullname', username)
                    user_email = user.get('email', '')
                    user_phone = user.get('phone', '')
                    user_role = user.get('role', 'Terminal User')
                    user_avatar = user.get('avatar', 'assets/images/avatar.png')
                else:
                    return jsonify({"status": "denied", "message": "Security vector mismatch. Access denied."}), 401

        if not user_found:
            return jsonify({"status": "denied", "message": "Identity not found in secure database."}), 401

        # Direct instant login for registered users
        user_profile = {
            "username": username,
            "fullname": user_fullname,
            "email": user_email,
            "phone": user_phone,
            "role": user_role if username != "ironman" else "Primary User // Administrator",
            "avatar": user_avatar
        }

        return jsonify({
            "status": "success",
            "success": True,
            "authorized": True,
            "message": "Authentication approved. Access granted.",
            "user": user_profile
        })

    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@auth_api.route('/api/auth/verify-otp', methods=['POST'])
def verify_otp():
    try:
        data = request.get_json() or {}
        raw_user = (data.get('username') or '').strip()
        raw_ident = (data.get('identifier') or '').strip()
        raw_email = (data.get('email') or '').strip()
        raw_phone = (data.get('phone') or '').strip()
        otp = str(data.get('otp', '')).strip()

        if not any([raw_user, raw_ident, raw_email, raw_phone]) or not otp:
            return jsonify({"status": "error", "message": "Username/Identifier and verification code are required."}), 400

        session_record = None
        for candidate in [
            raw_user.lower(),
            raw_ident.lower(),
            raw_email.lower(),
            raw_phone,
            raw_user,
            raw_ident,
            raw_email
        ]:
            if candidate and candidate in pending_sessions:
                session_record = pending_sessions[candidate]
                break

        if not session_record:
            return jsonify({"status": "error", "message": "No active pending authentication session for this user."}), 400

        if session_record['otp'] != otp:
            return jsonify({"status": "error", "message": "Invalid authentication code. Match failed."}), 400

        # Verification successful, complete action
        user_data = session_record['user_data']
        if session_record['action'] == 'register':
            mongo_col = get_mongo_collection()
            if mongo_col is not None:
                max_user = mongo_col.find_one(sort=[("unique_id", -1)])
                c = (max_user["unique_id"] + 1) if (max_user and "unique_id" in max_user) else 1

                if not mongo_col.find_one({"$or": [{"username": user_data["username"]}, {"email": user_data["email"]}]}):
                    mongo_col.insert_one({
                        "unique_id": c,
                        "email": user_data["email"].lower(),
                        "username": user_data["username"],
                        "password": user_data.get("password_hash") or generate_password_hash(user_data.get("password", "")),
                        "password_hash": user_data.get("password_hash") or generate_password_hash(user_data.get("password", "")),
                        "fullname": user_data["fullname"],
                        "phone": user_data.get("phone", ""),
                        "avatar": user_data.get("avatar", "assets/images/avatar.png"),
                        "createdAt": datetime.datetime.now(datetime.timezone.utc)
                    })

            # Always sync to local users.json so email/username login works even offline
            db = get_users_db()
            pass_hash = user_data.get("password_hash") or generate_password_hash(user_data.get("password", ""))
            db['users'][user_data["username"]] = {
                "username": user_data["username"],
                "password": pass_hash,
                "password_hash": pass_hash,
                "fullname": user_data["fullname"],
                "email": user_data["email"].lower(),
                "phone": user_data.get("phone", ""),
                "role": user_data["role"],
                "avatar": user_data.get("avatar", "assets/images/avatar.png")
            }
            save_users_db(db)

        # Clear pending session keys
        keys_to_delete = [k for k, v in pending_sessions.items() if v == session_record]
        for k in keys_to_delete:
            del pending_sessions[k]

        return jsonify({
            "status": "success",
            "success": True,
            "authorized": True,
            "message": "Verification complete. Security clearance approved.",
            "user": {
                "username": user_data['username'],
                "fullname": user_data['fullname'],
                "role": user_data.get('role', 'Terminal User'),
                "avatar": user_data.get('avatar', 'assets/images/avatar.png'),
                "email": user_data.get('email', '')
            }
        })

    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@auth_api.route('/api/auth/update-avatar', methods=['POST'])
def update_user_avatar():
    try:
        data = request.get_json() or {}
        username = (data.get('username') or '').strip().lower()
        avatar = data.get('avatar')

        if not username or not avatar:
            return jsonify({"status": "error", "message": "Username and avatar payload required."}), 400

        # Update in MongoDB if active
        mongo_col = get_mongo_collection()
        if mongo_col is not None:
            mongo_col.update_one(
                {"$or": [{"username": username}, {"email": username}]},
                {"$set": {"avatar": avatar}}
            )

        # Update in users.json
        db = get_users_db()
        if username in db.get('users', {}):
            db['users'][username]['avatar'] = avatar
            save_users_db(db)

        return jsonify({
            "status": "success",
            "message": "Identity photo vector updated successfully.",
            "avatar": avatar
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@auth_api.route('/api/auth/face', methods=['POST'])
def authenticate_face():
    try:
        data = request.get_json()
        if not data or 'image' not in data:
            return jsonify({"status": "error", "message": "No image payload received."}), 400

        image_data = data['image'].split(',')[1]
        image_bytes = base64.b64decode(image_data)
        np_arr = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)

        if img is None:
            return jsonify({"status": "error", "message": "Failed to decode frame."}), 400

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        faces = FACE_CASCADE.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))

        if len(faces) > 0:
            db = get_users_db()
            admin = db['users'].get('ironman', {
                "username": "ironman",
                "fullname": "Tony Stark",
                "role": "Primary User // Administrator",
                "avatar": "assets/images/avatar.png"
            })
            return jsonify({
                "status": "success",
                "authorized": True,
                "faces_detected": len(faces),
                "message": "Retinal profile verified. Access granted, Sir.",
                "user": {
                    "username": admin['username'],
                    "fullname": admin['fullname'],
                    "role": admin['role'],
                    "avatar": admin['avatar']
                }
            })
        else:
            return jsonify({
                "status": "denied",
                "authorized": False,
                "faces_detected": 0,
                "message": "Biometric mismatch."
            })

    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@auth_api.route('/api/auth/db-status', methods=['GET'])
def get_db_status():
    mongo_col = get_mongo_collection()
    if mongo_col is not None:
        try:
            count = mongo_col.count_documents({})
            db_name = os.getenv("MONGO_DB_NAME", "ManualAuth")
            return jsonify({
                "status": "connected",
                "engine": "MongoDB Atlas / Cloud Database",
                "database": db_name,
                "collection": "users",
                "total_users": count,
                "is_cloud": True,
                "message": "Connected to MongoDB Cloud database."
            })
        except Exception as e:
            return jsonify({
                "status": "error",
                "engine": "MongoDB",
                "error": str(e),
                "is_cloud": False
            }), 500
    else:
        db = get_users_db()
        users_count = len(db.get("users", {}))
        return jsonify({
            "status": "fallback",
            "engine": "Local JSON Cache (users.json)",
            "database": "data/users.json",
            "total_users": users_count,
            "is_cloud": False,
            "message": "Running on local secure storage. To connect MongoDB Atlas, set MONGO_URI in .env."
        })


@auth_api.route('/api/auth/forgot-password', methods=['POST'])
def forgot_password():
    """Initiate password reset by verifying username/email exists and dispatching an OTP."""
    try:
        data = request.get_json() or {}
        identifier = (data.get('identifier') or data.get('username') or data.get('email') or '').strip().lower()
        if not identifier:
            return jsonify({"status": "error", "message": "Username or email is required."}), 400

        target_user = None
        mongo_col = get_mongo_collection()
        if mongo_col is not None:
            mongo_user = mongo_col.find_one({
                "$or": [
                    {"email": {"$regex": f"^{re.escape(identifier)}$", "$options": "i"}},
                    {"username": {"$regex": f"^{re.escape(identifier)}$", "$options": "i"}}
                ]
            })
            if mongo_user:
                target_user = {
                    "username": mongo_user.get("username", identifier),
                    "email": mongo_user.get("email", ""),
                    "phone": mongo_user.get("phone", ""),
                    "fullname": mongo_user.get("fullname", identifier)
                }

        if not target_user:
            db = get_users_db()
            matched_key, local_user = _find_local_user(db, identifier)
            if local_user:
                target_user = {
                    "username": local_user.get("username", matched_key),
                    "email": local_user.get("email", ""),
                    "phone": local_user.get("phone", ""),
                    "fullname": local_user.get("fullname", matched_key)
                }

        if not target_user:
            return jsonify({"status": "error", "message": "Account not found in database. Please Sign Up first."}), 404

        otp_code = f"{random.randint(100000, 999999)}"
        session_obj = {
            "otp": otp_code,
            "action": "reset_password",
            "user_data": target_user
        }
        pending_sessions[target_user["username"].lower()] = session_obj
        if target_user.get("email"):
            pending_sessions[target_user["email"].lower()] = session_obj
        pending_sessions[identifier] = session_obj

        if target_user.get("email"):
            send_email_otp(target_user["email"], otp_code)
        if target_user.get("phone"):
            send_sms_otp(target_user["phone"], otp_code)

        return jsonify({
            "status": "otp_required",
            "success": True,
            "message": "Verification OTP dispatched for password reset.",
            "username": target_user["username"],
            "email": target_user.get("email", ""),
            "otp_code": otp_code
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@auth_api.route('/api/auth/reset-password', methods=['POST'])
def reset_password():
    """Verify OTP and update user password in MongoDB and local users.json."""
    try:
        data = request.get_json() or {}
        identifier = (data.get('identifier') or data.get('username') or data.get('email') or '').strip().lower()
        otp = str(data.get('otp', '')).strip()
        new_password = data.get('new_password') or data.get('password') or ''

        if not identifier or not otp or not new_password:
            return jsonify({"status": "error", "message": "Identifier, OTP, and new password are required."}), 400
        if len(new_password) < 4:
            return jsonify({"status": "error", "message": "New password must be at least 4 characters."}), 400

        session_record = pending_sessions.get(identifier)
        if not session_record or session_record.get("action") != "reset_password":
            return jsonify({"status": "error", "message": "No active password reset session. Request a new OTP."}), 400
        if session_record.get("otp") != otp:
            return jsonify({"status": "error", "message": "Invalid verification OTP."}), 400

        target_username = session_record["user_data"]["username"].lower()
        target_email = (session_record["user_data"].get("email") or "").lower()
        new_hash = generate_password_hash(new_password)

        mongo_col = get_mongo_collection()
        if mongo_col is not None:
            mongo_col.update_one(
                {"$or": [
                    {"username": {"$regex": f"^{re.escape(target_username)}$", "$options": "i"}},
                    {"email": {"$regex": f"^{re.escape(target_email)}$", "$options": "i"}}
                ]},
                {"$set": {"password": new_hash, "password_hash": new_hash}}
            )

        db = get_users_db()
        matched_key, local_user = _find_local_user(db, target_username)
        if not local_user and target_email:
            matched_key, local_user = _find_local_user(db, target_email)
        if local_user:
            local_user["password"] = new_hash
            local_user["password_hash"] = new_hash
            save_users_db(db)

        for k in [k for k, v in pending_sessions.items() if v == session_record]:
            del pending_sessions[k]

        return jsonify({
            "status": "success",
            "success": True,
            "message": "Password verified and updated. You may now log in with your new password."
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
