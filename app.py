import os
import json
import re
import secrets
import urllib.error
import urllib.request
from datetime import date, datetime
from decimal import Decimal
from functools import wraps
from math import asin, cos, radians, sin, sqrt

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, send_from_directory, session, url_for
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
from authlib.integrations.flask_client import OAuth


BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "development-only-secret-change-me")
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///livestock.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["UPLOAD_FOLDER"] = UPLOAD_DIR
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
app.config["ALLOWED_EXTENSIONS"] = {"jpg", "jpeg", "png", "pdf", "doc", "docx"}
app.config["CHATBOT_API_URL"] = os.getenv("CHATBOT_API_URL")
app.config["CHATBOT_API_KEY"] = os.getenv("CHATBOT_API_KEY")
app.config["CHATBOT_MODEL"] = os.getenv("CHATBOT_MODEL")
app.config["GOOGLE_CLIENT_ID"] = os.getenv("GOOGLE_CLIENT_ID")
app.config["GOOGLE_CLIENT_SECRET"] = os.getenv("GOOGLE_CLIENT_SECRET")

db = SQLAlchemy(app)
oauth = OAuth(app)
oauth.register(
    "google",
    client_id=app.config["GOOGLE_CLIENT_ID"],
    client_secret=app.config["GOOGLE_CLIENT_SECRET"],
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
)


class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    mobile = db.Column(db.String(20), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)
    active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    profile_picture = db.Column(db.String(255))

    farmer = db.relationship("Farmer", back_populates="user", uselist=False)
    doctor = db.relationship("VeterinaryDoctor", back_populates="user", uselist=False)


class Farmer(db.Model):
    __tablename__ = "farmers"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True)
    aadhaar_masked = db.Column(db.String(14))
    address = db.Column(db.String(255), nullable=False)
    village = db.Column(db.String(100), nullable=False)
    taluk = db.Column(db.String(100), nullable=False)
    district = db.Column(db.String(100), nullable=False)
    state = db.Column(db.String(100), nullable=False, default="Karnataka")
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    category = db.Column(db.String(50), default="General")
    user = db.relationship("User", back_populates="farmer")


class VeterinaryDoctor(db.Model):
    __tablename__ = "veterinary_doctors"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True)
    registration_number = db.Column(db.String(100), unique=True, nullable=False)
    qualification = db.Column(db.String(150))
    working_location = db.Column(db.String(150))
    assigned_district = db.Column(db.String(100))
    user = db.relationship("User", back_populates="doctor")


class Animal(db.Model):
    __tablename__ = "animals"
    id = db.Column(db.Integer, primary_key=True)
    animal_id = db.Column(db.String(30), unique=True, nullable=False)
    farmer_id = db.Column(db.Integer, db.ForeignKey("farmers.id"), nullable=False)
    animal_type = db.Column(db.String(30), nullable=False)
    breed = db.Column(db.String(100))
    age = db.Column(db.String(30))
    gender = db.Column(db.String(20))
    colour = db.Column(db.String(50))
    identification_marks = db.Column(db.String(255))
    purchase_date = db.Column(db.Date)
    health_information = db.Column(db.Text)
    photograph = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    farmer = db.relationship("Farmer", backref="animals")


class InsurancePolicy(db.Model):
    __tablename__ = "insurance_policies"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    provider = db.Column(db.String(150), nullable=False)
    coverage_amount = db.Column(db.Numeric(12, 2), nullable=False)
    premium_amount = db.Column(db.Numeric(12, 2), nullable=False)
    description = db.Column(db.Text)
    active = db.Column(db.Boolean, default=True)


class AnimalInsurance(db.Model):
    __tablename__ = "animal_insurance"
    id = db.Column(db.Integer, primary_key=True)
    policy_number = db.Column(db.String(40), unique=True, nullable=False)
    animal_id = db.Column(db.Integer, db.ForeignKey("animals.id"), nullable=False)
    policy_id = db.Column(db.Integer, db.ForeignKey("insurance_policies.id"), nullable=False)
    farmer_id = db.Column(db.Integer, db.ForeignKey("farmers.id"), nullable=False)
    payable_premium = db.Column(db.Numeric(12, 2), nullable=False)
    subsidy_amount = db.Column(db.Numeric(12, 2), default=0)
    status = db.Column(db.String(30), default="Pending")
    rejection_reason = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    animal = db.relationship("Animal")
    policy = db.relationship("InsurancePolicy")
    farmer = db.relationship("Farmer")


class InsuranceClaim(db.Model):
    __tablename__ = "insurance_claims"
    id = db.Column(db.Integer, primary_key=True)
    claim_id = db.Column(db.String(40), unique=True, nullable=False)
    insurance_id = db.Column(db.Integer, db.ForeignKey("animal_insurance.id"), nullable=False)
    farmer_id = db.Column(db.Integer, db.ForeignKey("farmers.id"), nullable=False)
    incident_date = db.Column(db.Date, nullable=False)
    claim_type = db.Column(db.String(50), nullable=False)
    description = db.Column(db.Text, nullable=False)
    animal_condition = db.Column(db.String(100))
    location = db.Column(db.String(255))
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    status = db.Column(db.String(40), default="Claim Submitted")
    approved_amount = db.Column(db.Numeric(12, 2))
    rejection_reason = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    insurance = db.relationship("AnimalInsurance")
    farmer = db.relationship("Farmer")


class ClaimEvidence(db.Model):
    __tablename__ = "claim_evidence"
    id = db.Column(db.Integer, primary_key=True)
    claim_id = db.Column(db.Integer, db.ForeignKey("insurance_claims.id"), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class DoctorAssignment(db.Model):
    __tablename__ = "doctor_assignments"
    id = db.Column(db.Integer, primary_key=True)
    claim_id = db.Column(db.Integer, db.ForeignKey("insurance_claims.id"), nullable=False)
    doctor_id = db.Column(db.Integer, db.ForeignKey("veterinary_doctors.id"), nullable=False)
    status = db.Column(db.String(40), default="Assigned")
    assigned_at = db.Column(db.DateTime, default=datetime.utcnow)
    claim = db.relationship("InsuranceClaim", backref="assignment")
    doctor = db.relationship("VeterinaryDoctor")


class VeterinaryReport(db.Model):
    __tablename__ = "veterinary_reports"
    id = db.Column(db.Integer, primary_key=True)
    claim_id = db.Column(db.Integer, db.ForeignKey("insurance_claims.id"), nullable=False)
    doctor_id = db.Column(db.Integer, db.ForeignKey("veterinary_doctors.id"), nullable=False)
    inspection_date = db.Column(db.DateTime)
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    animal_verified = db.Column(db.Boolean, default=False)
    identification_verified = db.Column(db.Boolean, default=False)
    health_findings = db.Column(db.Text)
    remarks = db.Column(db.Text)
    death_observations = db.Column(db.Text)
    status = db.Column(db.String(20), default="Draft")
    submitted_at = db.Column(db.DateTime)
    claim = db.relationship("InsuranceClaim", backref="reports")
    doctor = db.relationship("VeterinaryDoctor")


class InspectionEvidence(db.Model):
    __tablename__ = "inspection_evidence"
    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("veterinary_reports.id"), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class GovernmentScheme(db.Model):
    __tablename__ = "government_schemes"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    department = db.Column(db.String(200), nullable=False)
    category = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    objectives = db.Column(db.Text)
    eligibility = db.Column(db.Text)
    benefits = db.Column(db.Text)
    documents = db.Column(db.Text)
    application_process = db.Column(db.Text)
    official_link = db.Column(db.String(500))
    availability = db.Column(db.String(100), default="Check official portal")
    active = db.Column(db.Boolean, default=True)


class SchemeApplication(db.Model):
    __tablename__ = "scheme_applications"
    id = db.Column(db.Integer, primary_key=True)
    farmer_id = db.Column(db.Integer, db.ForeignKey("farmers.id"), nullable=False)
    scheme_id = db.Column(db.Integer, db.ForeignKey("government_schemes.id"), nullable=False)
    status = db.Column(db.String(40), default="Pending verification")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    farmer = db.relationship("Farmer")
    scheme = db.relationship("GovernmentScheme")


class Notification(db.Model):
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Payment(db.Model):
    __tablename__ = "payments"
    id = db.Column(db.Integer, primary_key=True)
    claim_id = db.Column(db.Integer, db.ForeignKey("insurance_claims.id"), nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    status = db.Column(db.String(30), default="Pending")
    transaction_reference = db.Column(db.String(100))
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)
    claim = db.relationship("InsuranceClaim", backref="payment")


class SupportTicket(db.Model):
    __tablename__ = "support_tickets"
    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.String(40), unique=True, nullable=False)
    farmer_id = db.Column(db.Integer, db.ForeignKey("farmers.id"), nullable=False)
    category = db.Column(db.String(80), nullable=False)
    description = db.Column(db.Text, nullable=False)
    contact_phone = db.Column(db.String(20), nullable=False)
    attachment = db.Column(db.String(255))
    status = db.Column(db.String(20), default="Open")
    admin_response = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)
    farmer = db.relationship("Farmer")


def notify(user_id, message):
    db.session.add(Notification(user_id=user_id, message=message))


def login_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                flash("Please log in to continue.", "warning")
                return redirect(url_for("login"))
            if roles and session.get("role") not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def current_user():
    return db.session.get(User, session["user_id"]) if "user_id" in session else None


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in app.config["ALLOWED_EXTENSIONS"]


def save_upload(file_storage):
    if not file_storage or not file_storage.filename:
        return None
    if not allowed_file(file_storage.filename):
        raise ValueError("Unsupported file type.")
    filename = secure_filename(file_storage.filename)
    filename = f"{secrets.token_hex(8)}_{filename}"
    file_storage.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))
    return filename


def generate_animal_id(animal_type):
    prefix = animal_type.upper()[:3]
    sequence = Animal.query.count() + 1
    while True:
        candidate = f"LIV-{prefix}-{date.today().year}-{sequence:04d}"
        if not Animal.query.filter_by(animal_id=candidate).first():
            return candidate
        sequence += 1


FARMER_ISSUE_CATEGORIES = (
    "Farmer Registration Issues",
    "Login and Password Issues",
    "Animal Registration Issues",
    "Animal ID Problems",
    "Insurance Application Issues",
    "Government Schemes and Subsidies",
    "Insurance Claim Issues",
    "Veterinary Doctor Visit Issues",
    "Document Upload Problems",
    "Payment and Settlement Issues",
)


def classify_farmer_question(message):
    text = message.lower().replace("\u200c", "").replace("\u200d", "")
    text = text.replace("buffallo", "buffalo").replace("buffaloe", "buffalo")
    text = re.sub(r"[^\w\s\u0C80-\u0CFF'’]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    contains = lambda *terms: any(term in text for term in terms)

    if contains("payment", "paid", "payout", "settlement", "bank transfer", "transaction", "money", "cash", "credited", "ಪಾವತಿ", "ಹಣ", "ಸೆಟಲ್"):
        return "Payment and Settlement Issues"
    if contains("upload", "uploaded", "uploading", "attachment", "document", "file", "pdf", "photo", "image", "ದಾಖಲೆ", "ಅಪ್ಲೋಡ್", "ಫೋಟೋ", "ಫೈಲ್"):
        return "Document Upload Problems"
    if contains("scheme", "subsidy", "nlm", "lhdcp", "gokul", "kcc", "ಯೋಜನೆ", "ಸಬ್ಸಿಡಿ"):
        return "Government Schemes and Subsidies"
    if contains("doctor", "docter", "veterinary", "vet", "inspection", "field visit", "home visit", "ಪಶುವೈದ್ಯ", "ವೈದ್ಯ", "ಭೇಟಿ", "ತಪಾಸಣೆ"):
        return "Veterinary Doctor Visit Issues"
    if contains("claim", "reimbursement", "incident claim", "ಕ್ಲೇಮ್", "ಹಕ್ಕು", "ಪರಿಹಾರ"):
        return "Insurance Claim Issues"
    if contains("insurance", "insur", "insurence", "policy", "premium", "ವಿಮೆ", "ಪಾಲಿಸಿ", "ಪ್ರೀಮಿಯಂ"):
        return "Insurance Application Issues"
    animal_id_pattern = re.search(
        r"\b(?:cow|buffalo|ox|animal|cattle)\s+(?:id|number|identifier)\b",
        text,
    )
    if (contains("animal id", "animal identification", "tag number", "ear tag", "tag id",
                 "liv cow", "liv ox", "liv buf", "ಗುರುತು ಸಂಖ್ಯೆ", "ಪಶು ಐಡಿ")
            or animal_id_pattern
            or (contains(" tag ") and contains("missing", "not show", "not appear", "generat"))
            or (contains(" id ", " id", "ಗುರುತು") and contains("generat", "missing", "not show", "not appear", "ಬಂದಿಲ್ಲ", "ಕಾಣುತ್ತಿಲ್ಲ"))):
        return "Animal ID Problems"

    issue_words = (
        "fail", "error", "problem", "not working", "doesnt work", "doesn't work",
        "cannot", "can't", "unable", "stuck", "reject", "not save", "not saved",
        "not accept", "not submit", "won't", "issue", "broken", "ಸಮಸ್ಯೆ", "ಆಗುತ್ತಿಲ್ಲ",
        "ಮಾಡಲಾಗುತ್ತಿಲ್ಲ", "ದೋಷ", "ಕೆಲಸ ಮಾಡುತ್ತಿಲ್ಲ", "registartion", "registation",
        "regstration", "registraton", "registeration",
    )
    animal_terms = ("cow", "buffalo", "ox", "animal", "cattle", "ಹಸು", "ಎಮ್ಮೆ", "ಎತ್ತು", "ಪಶು")
    registration_terms = ("registr", "regist", "register", "enrol", "signup", "sign up", "ನೋಂದಣಿ", "ನೋಂದಾಯಿಸ")
    is_issue = contains(*issue_words)
    has_animal = contains(*animal_terms)
    has_registration = contains(*registration_terms)

    if has_animal and has_registration:
        return "Animal Registration Issues"
    if contains("login", "log in", "sign in", "password", "passcode", "otp", "ಲಾಗಿನ್", "ಪಾಸ್ವರ್ಡ್", "ಗುಪ್ತಪದ", "ಪ್ರವೇಶ"):
        return "Login and Password Issues"
    if contains("farmer registration", "farmer account", "my account", "profile", "farmer details", "ರೈತ ನೋಂದಣಿ", "ರೈತ ಖಾತೆ"):
        return "Farmer Registration Issues"
    if has_registration or (is_issue and contains("farmer", "ರೈತ")):
        return "Farmer Registration Issues"
    if has_animal and is_issue:
        return "Animal Registration Issues"

    common_registration_misspellings = ("registartion", "registation", "regstration", "registraton", "registeration")
    if contains(*common_registration_misspellings):
        return "Animal Registration Issues" if has_animal else "Farmer Registration Issues"
    return None


def is_issue_query(message):
    text = message.lower()
    return any(term in text for term in (
        "fail", "error", "problem", "not working", "doesnt work", "doesn't work",
        "cannot", "can't", "unable", "stuck", "not save", "not saved",
        "not accept", "not submit", "won't", "issue", "broken", "delayed",
        "missing", "not received", "not recieved", "not arrive", "not showing", "pending too long", "ಕಾಣುತ್ತಿಲ್ಲ",
        "no payment", "not credited", "hasn't arrived", "hasnt arrived",
        "haven't received", "havent received", "hasn't visited", "hasnt visited",
        "has not visited", "never visited", "never came", "has not come",
        "didn't visit", "didnt visit", "not contacted", "no doctor",
        "not assigned", "not scheduled", "denied", "rejected",
        "ಭೇಟಿ ಆಗಿಲ್ಲ", "ವಿಳಂಬ", "ಸ್ವೀಕರಿಸುತ್ತಿಲ್ಲ", "ತಪ್ಪಾಗಿದೆ", "ಆಗುತ್ತಿಲ್ಲ", "ಆಗಿಲ್ಲ", "ಮಾಡಲಾಗುತ್ತಿಲ್ಲ",
        "ಸಮಸ್ಯೆ", "ದೋಷ", "ಬಾಕಿ", "ಬಂದಿಲ್ಲ",
    ))


TROUBLESHOOTING_GUIDES = {
    "Farmer Registration Issues": {
        "reason": "The form may be missing a required field, the mobile/email may already be registered, or the network may have interrupted submission.",
        "steps": ["Check required name, mobile, email, address, village, taluk and district fields.", "Use a valid email and mobile number; try signing in if you may already have an account.", "Retry once on a stable connection and check for the success message before submitting again."],
        "next": "If registration still fails, note the field or error message and try again after refreshing the registration page.",
    },
    "Login and Password Issues": {
        "reason": "A wrong role-specific login page, email/mobile typo, password mismatch or inactive account can block sign-in.",
        "steps": ["Choose the Farmer login page.", "Enter the email or mobile number registered to your account and check for typing errors.", "If the password is not accepted, contact the administrator to reset it; never share your password or OTP in chat."],
        "next": "Try the Farmer login page in a fresh browser tab and verify your registered email/mobile. Do not send passwords or OTPs.",
    },
    "Animal Registration Issues": {
        "reason": "Animal type, breed, age, gender or identification details may be missing, or an uploaded photograph may use an unsupported format.",
        "steps": ["Select Cow, Ox or Buffalo and complete the animal details.", "Use a JPG or PNG photograph, or continue without one if optional.", "Submit once and check your dashboard for the generated Animal ID."],
        "next": "Open the animal form again and check each required field. If the record was already saved, do not submit a duplicate; check your dashboard first.",
    },
    "Animal ID Problems": {
        "reason": "An Animal ID is created only after the animal record has been successfully saved; it is not generated for an unsaved draft.",
        "steps": ["Open Farmer Dashboard and check the Animals list.", "Open the animal details to view its saved Animal ID.", "If the animal is absent, complete and submit registration; if it is present without an ID, raise a support ticket."],
        "next": "Search the dashboard by animal type and breed. Do not use an example ID as a real identifier.",
    },
    "Insurance Application Issues": {
        "reason": "Insurance applications require a registered animal and an available active policy; new applications may remain pending admin review.",
        "steps": ["Confirm the animal appears in your dashboard.", "Choose one of the active policies and review its coverage, premium and full provider terms.", "Submit once and check your insurance application status for pending, approved or rejected."],
        "next": "Check the application status and any rejection reason. Contact the administrator if it remains pending or the policy is unavailable.",
    },
    "Government Schemes and Subsidies": {
        "reason": "Scheme rules and availability can vary by location and change over time; a scheme is not automatically an insurance subsidy.",
        "steps": ["Open Government Schemes and select the scheme you mean.", "Review its eligibility, documents, benefits and official website link.", "Confirm current rules with the linked department or district office before applying; no unconfigured subsidy rate is assumed here."],
        "next": "Check the official scheme portal or district Animal Husbandry office and submit the scheme application there when directed.",
    },
    "Insurance Claim Issues": {
        "reason": "A claim can be blocked if the animal has no approved insurance application, required incident details are missing, or review is still in progress.",
        "steps": ["Confirm the animal’s insurance application is approved.", "Submit the incident date, claim type, description and supporting evidence through New Claim.", "Track the claim status and veterinary report from your dashboard; only an admin decides approval."],
        "next": "Open the claim details and check its latest status, evidence and rejection reason. Contact the administrator if the status does not progress.",
    },
    "Veterinary Doctor Visit Issues": {
        "reason": "A visit can only be tracked after an admin assigns a doctor; assignment and report submission have separate statuses.",
        "steps": ["Open the claim status and confirm a doctor is assigned.", "Check the claim location and the assignment status shown in your account.", "If the visit is overdue or the contact is unavailable, contact the district veterinary office or admin; do not treat a draft report as submitted."],
        "next": "Ask the administrator to review the assignment and visit schedule. A doctor cannot approve the claim or sanction payment.",
    },
    "Document Upload Problems": {
        "reason": "Unsupported file types, a file larger than the 25 MB request limit, or an incomplete upload can cause a document to be missing.",
        "steps": ["Use JPG, JPEG, PNG, PDF, DOC or DOCX files.", "Keep each request within the 25 MB size limit and use a clear filename.", "Wait for the success response, then open the claim or report again to verify the evidence is listed."],
        "next": "Try a smaller JPG/PNG image or PDF. If upload still fails, raise a support ticket and attach a screenshot or the affected file if possible.",
    },
    "Payment and Settlement Issues": {
        "reason": "A payment is created only after an admin approves the claim; approved and paid are different statuses.",
        "steps": ["Open your claim and verify that it is approved.", "Check the payment status shown for that claim: Pending, Processing or Paid.", "If marked Paid but not received, verify your bank details privately with the insurer/admin; do not post account numbers in chat."],
        "next": "Provide the claim ID and displayed payment status to the administrator. Never share full bank details, card numbers or OTPs in chat.",
    },
}


def troubleshooting_reply(category, language):
    guide = TROUBLESHOOTING_GUIDES[category]
    if language == "kn":
        translations = {
            "Farmer Registration Issues": (
                "ರೈತ ನೋಂದಣಿ ಸಮಸ್ಯೆಗಳು", "ಅಗತ್ಯ ವಿವರಗಳು ಕಾಣೆಯಾಗಿರಬಹುದು, ಮೊಬೈಲ್/ಇಮೇಲ್ ಈಗಾಗಲೇ ಬಳಕೆಯಲ್ಲಿರಬಹುದು ಅಥವಾ ನೆಟ್‌ವರ್ಕ್ ಅಡಚಣೆ ಆಗಿರಬಹುದು.",
                ["ಹೆಸರು, ಮೊಬೈಲ್, ಇಮೇಲ್, ವಿಳಾಸ, ಗ್ರಾಮ, ತಾಲೂಕು ಮತ್ತು ಜಿಲ್ಲೆ ಭರ್ತಿ ಮಾಡಿ.", "ಸರಿಯಾದ ಇಮೇಲ್/ಮೊಬೈಲ್ ಬಳಸಿ; ಖಾತೆ ಈಗಾಗಲೇ ಇದ್ದರೆ ಲಾಗಿನ್ ಪ್ರಯತ್ನಿಸಿ.", "ಸ್ಥಿರ ಸಂಪರ್ಕದಲ್ಲಿ ಮತ್ತೆ ಸಲ್ಲಿಸಿ; ಯಶಸ್ಸಿನ ಸಂದೇಶ ಬಂದಿದೆಯೇ ಪರಿಶೀಲಿಸಿ."],
                "ಇನ್ನೂ ಆಗದಿದ್ದರೆ ದೋಷ ಸಂದೇಶವನ್ನು ಗಮನಿಸಿ ನೋಂದಣಿ ಪುಟವನ್ನು ಮರುತೆರೆದು ಪ್ರಯತ್ನಿಸಿ.",
            ),
            "Login and Password Issues": (
                "ಲಾಗಿನ್ ಮತ್ತು ಪಾಸ್‌ವರ್ಡ್ ಸಮಸ್ಯೆಗಳು", "ತಪ್ಪು ಲಾಗಿನ್ ಪುಟ, ಇಮೇಲ್/ಮೊಬೈಲ್ ತಪ್ಪು ಅಥವಾ ಪಾಸ್‌ವರ್ಡ್ ಹೊಂದಿಕೆಯಾಗದಿರಬಹುದು.",
                ["ರೈತ ಲಾಗಿನ್ ಪುಟ ಆಯ್ಕೆಮಾಡಿ.", "ನೋಂದಾಯಿಸಿದ ಇಮೇಲ್ ಅಥವಾ ಮೊಬೈಲ್ ಸರಿಯಾಗಿದೆಯೇ ನೋಡಿ.", "ಪಾಸ್‌ವರ್ಡ್ ಸ್ವೀಕರಿಸದಿದ್ದರೆ ನಿರ್ವಾಹಕರನ್ನು ಸಂಪರ್ಕಿಸಿ; ಪಾಸ್‌ವರ್ಡ್ ಅಥವಾ OTP ಹಂಚಬೇಡಿ."],
                "ಹೊಸ ಟ್ಯಾಬ್‌ನಲ್ಲಿ ರೈತ ಲಾಗಿನ್ ಪ್ರಯತ್ನಿಸಿ. ಪಾಸ್‌ವರ್ಡ್ ಅಥವಾ OTP ಅನ್ನು ಚಾಟ್‌ನಲ್ಲಿ ಕಳುಹಿಸಬೇಡಿ.",
            ),
            "Animal Registration Issues": (
                "ಪಶು ನೋಂದಣಿ ಸಮಸ್ಯೆಗಳು", "ಪಶು ವಿವರಗಳು ಅಪೂರ್ಣವಾಗಿರಬಹುದು ಅಥವಾ ಫೋಟೋ ಮಾದರಿ ಬೆಂಬಲಿತವಾಗಿರದಿರಬಹುದು.",
                ["ಹಸು, ಎತ್ತು ಅಥವಾ ಎಮ್ಮೆ ಆಯ್ಕೆಮಾಡಿ ಮತ್ತು ವಿವರಗಳನ್ನು ತುಂಬಿ.", "JPG ಅಥವಾ PNG ಫೋಟೋ ಬಳಸಿ; ಫೋಟೋ ಐಚ್ಛಿಕವಾಗಿದ್ದರೆ ಅದನ್ನು ಬಿಡಬಹುದು.", "ಒಮ್ಮೆ ಸಲ್ಲಿಸಿ ಮತ್ತು ಡ್ಯಾಶ್‌ಬೋರ್ಡ್‌ನಲ್ಲಿ Animal ID ಪರಿಶೀಲಿಸಿ."],
                "ಮತ್ತೆ ಸಲ್ಲಿಸುವ ಮೊದಲು ಡ್ಯಾಶ್‌ಬೋರ್ಡ್ ಪರಿಶೀಲಿಸಿ; ಈಗಾಗಲೇ ಉಳಿಸಿದ ಪಶುವನ್ನು ನಕಲಿಸಬೇಡಿ.",
            ),
            "Animal ID Problems": (
                "ಪಶು ಗುರುತು ಸಂಖ್ಯೆ ಸಮಸ್ಯೆಗಳು", "ಪಶು ನೋಂದಣಿ ಯಶಸ್ವಿಯಾಗಿ ಉಳಿಸಿದ ನಂತರವೇ Animal ID ರಚನೆಯಾಗುತ್ತದೆ.",
                ["ರೈತ ಡ್ಯಾಶ್‌ಬೋರ್ಡ್‌ನ ಪಶುಗಳ ಪಟ್ಟಿಯನ್ನು ತೆರೆಯಿರಿ.", "ವಿವರಗಳನ್ನು ತೆರೆದು ಉಳಿಸಿದ Animal ID ನೋಡಿ.", "ಪಶು ದಾಖಲೆ ಇಲ್ಲದಿದ್ದರೆ ನೋಂದಣಿ ಸಲ್ಲಿಸಿ; ID ಕಾಣದಿದ್ದರೆ ಸಹಾಯ ಟಿಕೆಟ್ ಸಲ್ಲಿಸಿ."],
                "ಉದಾಹರಣೆ ID ಅನ್ನು ನಿಜವಾದ ID ಎಂದು ಬಳಸಬೇಡಿ.",
            ),
            "Insurance Application Issues": (
                "ವಿಮಾ ಅರ್ಜಿ ಸಮಸ್ಯೆಗಳು", "ನೋಂದಾಯಿಸಿದ ಪಶು ಮತ್ತು ಸಕ್ರಿಯ ಪಾಲಿಸಿ ಅಗತ್ಯ; ಹೊಸ ಅರ್ಜಿ ನಿರ್ವಾಹಕರ ಪರಿಶೀಲನೆಗೆ ಬಾಕಿಯಾಗಿರಬಹುದು.",
                ["ಪಶು ಡ್ಯಾಶ್‌ಬೋರ್ಡ್‌ನಲ್ಲಿ ಕಾಣುತ್ತದೆಯೇ ಪರಿಶೀಲಿಸಿ.", "ಸಕ್ರಿಯ ಪಾಲಿಸಿ, ಕವರ್ ಮತ್ತು ಪ್ರೀಮಿಯಂ ಪರಿಶೀಲಿಸಿ.", "ಒಮ್ಮೆ ಸಲ್ಲಿಸಿ ಮತ್ತು ಅರ್ಜಿ ಸ್ಥಿತಿ ಪರಿಶೀಲಿಸಿ."],
                "ಸ್ಥಿತಿ ಬದಲಾಗದಿದ್ದರೆ ಅಥವಾ ಪಾಲಿಸಿ ಲಭ್ಯವಿಲ್ಲದಿದ್ದರೆ ನಿರ್ವಾಹಕರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
            ),
            "Government Schemes and Subsidies": (
                "ಸರ್ಕಾರಿ ಯೋಜನೆಗಳು ಮತ್ತು ಸಬ್ಸಿಡಿ", "ಯೋಜನೆ ನಿಯಮಗಳು ಸ್ಥಳ ಮತ್ತು ಸಮಯಕ್ಕೆ ಅನುಗುಣವಾಗಿ ಬದಲಾಗಬಹುದು; ಪ್ರತಿಯೊಂದು ಯೋಜನೆಯೂ ವಿಮಾ ಸಬ್ಸಿಡಿ ಅಲ್ಲ.",
                ["ಸರ್ಕಾರಿ ಯೋಜನೆಗಳ ಪುಟ ತೆರೆಯಿರಿ.", "ಅರ್ಹತೆ, ದಾಖಲೆಗಳು, ಪ್ರಯೋಜನ ಮತ್ತು ಅಧಿಕೃತ ಲಿಂಕ್ ನೋಡಿ.", "ಅರ್ಜಿ ಸಲ್ಲಿಸುವ ಮೊದಲು ಅಧಿಕೃತ ಇಲಾಖೆಯಲ್ಲಿ ಇತ್ತೀಚಿನ ನಿಯಮ ಪರಿಶೀಲಿಸಿ."],
                "ಅಧಿಕೃತ ಪೋರ್ಟಲ್ ಅಥವಾ ಜಿಲ್ಲಾ ಪಶುಸಂಗೋಪನಾ ಕಚೇರಿಯಿಂದ ದೃಢೀಕರಿಸಿ.",
            ),
            "Insurance Claim Issues": (
                "ವಿಮಾ ಕ್ಲೇಮ್ ಸಮಸ್ಯೆಗಳು", "ಅನುಮೋದಿತ ವಿಮೆ ಇಲ್ಲದಿರಬಹುದು, ಘಟನೆ ವಿವರಗಳು ಅಪೂರ್ಣವಾಗಿರಬಹುದು ಅಥವಾ ಪರಿಶೀಲನೆ ನಡೆಯುತ್ತಿರಬಹುದು.",
                ["ಪಶುವಿನ ವಿಮಾ ಅರ್ಜಿ ಅನುಮೋದಿತವಾಗಿದೆಯೇ ಪರಿಶೀಲಿಸಿ.", "ಘಟನೆ ದಿನಾಂಕ, ಕ್ಲೇಮ್ ಪ್ರಕಾರ, ವಿವರಣೆ ಮತ್ತು ದಾಖಲೆಗಳನ್ನು ಸಲ್ಲಿಸಿ.", "ಡ್ಯಾಶ್‌ಬೋರ್ಡ್‌ನಲ್ಲಿ ಕ್ಲೇಮ್ ಮತ್ತು ಪಶುವೈದ್ಯ ವರದಿ ಸ್ಥಿತಿ ನೋಡಿ."],
                "ಕ್ಲೇಮ್ ವಿವರಗಳಲ್ಲಿ ಸ್ಥಿತಿ, ದಾಖಲೆ ಮತ್ತು ನಿರಾಕರಣೆಯ ಕಾರಣ ಪರಿಶೀಲಿಸಿ; ನಿರ್ವಾಹಕರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
            ),
            "Veterinary Doctor Visit Issues": (
                "ಪಶುವೈದ್ಯರ ಭೇಟಿ ಸಮಸ್ಯೆಗಳು", "ನಿರ್ವಾಹಕರು ವೈದ್ಯರನ್ನು ನಿಯೋಜಿಸಿದ ನಂತರವೇ ಭೇಟಿ ಸ್ಥಿತಿ ಲಭ್ಯವಾಗುತ್ತದೆ.",
                ["ಕ್ಲೇಮ್ ಸ್ಥಿತಿಯಲ್ಲಿ ವೈದ್ಯರನ್ನು ನಿಯೋಜಿಸಿರುವುದನ್ನು ಪರಿಶೀಲಿಸಿ.", "ನಿಯೋಜನೆ ಮತ್ತು ವಿಳಾಸದ ವಿವರ ನೋಡಿ.", "ಭೇಟಿ ವಿಳಂಬವಾದರೆ ನಿರ್ವಾಹಕ ಅಥವಾ ಜಿಲ್ಲಾ ಪಶುವೈದ್ಯ ಕಚೇರಿ ಸಂಪರ್ಕಿಸಿ."],
                "ವೇಳಾಪಟ್ಟಿ ಪರಿಶೀಲಿಸಲು ನಿರ್ವಾಹಕರನ್ನು ಕೇಳಿ; ಕರಡು ವರದಿ ಸಲ್ಲಿಸಿದ ವರದಿಯಲ್ಲ.",
            ),
            "Document Upload Problems": (
                "ದಾಖಲೆ ಅಪ್‌ಲೋಡ್ ಸಮಸ್ಯೆಗಳು", "ಬೆಂಬಲಿತವಲ್ಲದ ಫೈಲ್, 25 MB ಮಿತಿಗಿಂತ ದೊಡ್ಡ ಫೈಲ್ ಅಥವಾ ಅಪೂರ್ಣ ಅಪ್‌ಲೋಡ್ ಕಾರಣವಾಗಿರಬಹುದು.",
                ["JPG, JPEG, PNG, PDF, DOC ಅಥವಾ DOCX ಬಳಸಿ.", "ಫೈಲ್ 25 MB ಗಿಂತ ಚಿಕ್ಕದಿರಲಿ.", "ಯಶಸ್ಸಿನ ಸಂದೇಶದ ನಂತರ ಕ್ಲೇಮ್ ಅಥವಾ ವರದಿಯಲ್ಲಿ ಫೈಲ್ ಕಾಣುತ್ತದೆಯೇ ನೋಡಿ."],
                "ಚಿಕ್ಕ ಚಿತ್ರ ಅಥವಾ PDF ಪ್ರಯತ್ನಿಸಿ; ಆಗದಿದ್ದರೆ ಸ್ಕ್ರೀನ್‌ಶಾಟ್‌ನೊಂದಿಗೆ ಸಹಾಯ ಟಿಕೆಟ್ ತೆರೆಯಿರಿ.",
            ),
            "Payment and Settlement Issues": (
                "ಪಾವತಿ ಮತ್ತು ಇತ್ಯರ್ಥ ಸಮಸ್ಯೆಗಳು", "ನಿರ್ವಾಹಕರು ಕ್ಲೇಮ್ ಅನುಮೋದಿಸಿದ ನಂತರವೇ ಪಾವತಿ ರಚನೆಯಾಗುತ್ತದೆ; ಅನುಮೋದನೆ ಮತ್ತು ಪಾವತಿ ಬೇರೆ ಸ್ಥಿತಿಗಳು.",
                ["ಕ್ಲೇಮ್ ಅನುಮೋದಿತವಾಗಿದೆಯೇ ಪರಿಶೀಲಿಸಿ.", "ಪಾವತಿ ಸ್ಥಿತಿ Pending, Processing ಅಥವಾ Paid ಎಂದು ನೋಡಿ.", "Paid ಆಗಿದ್ದರೂ ಹಣ ಬರದಿದ್ದರೆ ಬ್ಯಾಂಕ್ ವಿವರಗಳನ್ನು ಖಾಸಗಿಯಾಗಿ ಪರಿಶೀಲಿಸಿ; ಚಾಟ್‌ನಲ್ಲಿ ಖಾತೆ ಸಂಖ್ಯೆ/OTP ಹಂಚಬೇಡಿ."],
                "ಕ್ಲೇಮ್ ID ಮತ್ತು ಪಾವತಿ ಸ್ಥಿತಿಯನ್ನು ನಿರ್ವಾಹಕರಿಗೆ ನೀಡಿ. ಬ್ಯಾಂಕ್ ವಿವರ ಅಥವಾ OTP ಹಂಚಬೇಡಿ.",
            ),
        }
        title, reason, steps, next_step = translations[category]
        reply = f"ವರ್ಗ: {title}\nಸಂಭಾವ್ಯ ಕಾರಣ: {reason}\nಪರಿಹಾರ ಕ್ರಮಗಳು:\n"
        reply += "\n".join(f"{index}. {step}" for index, step in enumerate(steps, 1))
        reply += f"\n\nಇದು ಪರಿಹಾರವಾಯಿತೇ? ಹೌದು ಅಥವಾ ಇಲ್ಲ ಎಂದು ಉತ್ತರಿಸಿ.\nಪರಿಹಾರವಾಗದಿದ್ದರೆ ಮುಂದಿನ ಕ್ರಮ: {next_step}"
        return reply
    reply = f"Category: {category}\nPossible reason: {guide['reason']}\nTry these steps:\n"
    reply += "\n".join(f"{index}. {step}" for index, step in enumerate(guide["steps"], 1))
    reply += f"\n\nDid this solve it? Reply Yes or No.\nIf not solved, try this next: {guide['next']}"
    return reply


def handle_support_conversation(message, language, upload=None):
    state = session.get("krishimitra_support_state")
    if not state:
        return None
    text = (message or "").strip()
    lowered = text.lower()
    yes = lowered in {"yes", "y", "solved", "ಹೌದು", "ಪರಿಹಾರವಾಯಿತು"}
    no = lowered in {"no", "n", "not solved", "ಇಲ್ಲ", "ಆಗಿಲ್ಲ", "ಪರಿಹಾರವಾಗಿಲ್ಲ"}

    if state["step"] in {"feedback", "retry", "ticket_offer"} and not (yes or no):
        session.pop("krishimitra_support_state", None)
        return None
    if state["step"] == "feedback":
        if yes:
            session.pop("krishimitra_support_state", None)
            return {"reply": "Glad it’s resolved. You can ask me about another application issue anytime." if language == "en" else "ಸಮಸ್ಯೆ ಪರಿಹಾರವಾದುದು ಸಂತೋಷ. ಬೇರೆ ಸಮಸ್ಯೆಗೆ ಯಾವಾಗಲೂ ಕೇಳಿ.", "suggestions": []}
        state["step"] = "retry"
        session["krishimitra_support_state"] = state
        return {"reply": "Try the next step from the troubleshooting guide above. Did that solve it? Reply Yes or No." if language == "en" else "ಮೇಲಿನ ಮಾರ್ಗದರ್ಶಿಯ ಮುಂದಿನ ಕ್ರಮ ಪ್ರಯತ್ನಿಸಿ. ಪರಿಹಾರವಾಯಿತೇ? ಹೌದು ಅಥವಾ ಇಲ್ಲ ಎಂದು ಉತ್ತರಿಸಿ.", "suggestions": ["Yes", "No"]}
    if state["step"] == "retry":
        if yes:
            session.pop("krishimitra_support_state", None)
            return {"reply": "Great, the issue is marked resolved for this chat." if language == "en" else "ಚೆನ್ನಾಗಿದೆ, ಈ ಚಾಟ್‌ನಲ್ಲಿ ಸಮಸ್ಯೆ ಪರಿಹಾರವಾಗಿದೆ.", "suggestions": []}
        state["step"] = "ticket_offer"
        session["krishimitra_support_state"] = state
        return {"reply": "Would you like me to create an admin support ticket? Reply Yes or No." if language == "en" else "ನಿರ್ವಾಹಕರಿಗೆ ಸಹಾಯ ಟಿಕೆಟ್ ತೆರೆಯಬೇಕೇ? ಹೌದು ಅಥವಾ ಇಲ್ಲ ಎಂದು ಉತ್ತರಿಸಿ.", "suggestions": ["Yes", "No"]}
    if state["step"] == "ticket_offer":
        if not yes:
            session.pop("krishimitra_support_state", None)
            return {"reply": "Okay. You can return to this assistant whenever you need help." if language == "en" else "ಸರಿ. ಸಹಾಯ ಬೇಕಾದಾಗ ಮತ್ತೆ ಕೇಳಿ.", "suggestions": []}
        state["step"] = "ticket_description"
        session["krishimitra_support_state"] = state
        return {"reply": "Describe the problem and what you already tried. Your account mobile will be used as the contact number; do not include passwords, OTPs or bank details." if language == "en" else "ಸಮಸ್ಯೆ ಮತ್ತು ನೀವು ಪ್ರಯತ್ನಿಸಿದ ಕ್ರಮಗಳನ್ನು ವಿವರಿಸಿ. ಖಾತೆಯ ಮೊಬೈಲ್ ಸಂಪರ್ಕ ಸಂಖ್ಯೆಯಾಗಿ ಬಳಸಲಾಗುತ್ತದೆ; ಪಾಸ್‌ವರ್ಡ್, OTP ಅಥವಾ ಬ್ಯಾಂಕ್ ವಿವರ ಸೇರಿಸಬೇಡಿ.", "suggestions": []}
    if state["step"] == "ticket_description":
        if len(text) < 6 or len(text) > 4000:
            return {"reply": "Please describe the issue in 6 to 4,000 characters." if language == "en" else "ಸಮಸ್ಯೆಯನ್ನು 6 ರಿಂದ 4,000 ಅಕ್ಷರಗಳಲ್ಲಿ ವಿವರಿಸಿ.", "suggestions": []}
        state["description"] = text
        state["step"] = "ticket_confirm"
        session["krishimitra_support_state"] = state
        suffix = current_user().mobile[-4:]
        return {"reply": f"Review your {state['category']} ticket description and contact ending in {suffix}. Attach an optional screenshot/document now, then reply “confirm” to create the ticket or “cancel”." if language == "en" else f"{state['category']} ಟಿಕೆಟ್ ವಿವರಣೆ ಮತ್ತು {suffix} ಅಂತ್ಯದ ಸಂಪರ್ಕ ಸಂಖ್ಯೆಯನ್ನು ಪರಿಶೀಲಿಸಿ. ಐಚ್ಛಿಕ ದಾಖಲೆ ಲಗತ್ತಿಸಿ, ಟಿಕೆಟ್ ತೆರೆಯಲು “confirm” ಅಥವಾ ರದ್ದುಗೊಳಿಸಲು “cancel” ಎಂದು ಬರೆಯಿರಿ.", "suggestions": ["confirm", "cancel"]}
    if state["step"] == "ticket_confirm":
        if lowered in {"cancel", "no", "ಇಲ್ಲ", "ರದ್ದು"}:
            session.pop("krishimitra_support_state", None)
            return {"reply": "Support ticket cancelled; no ticket was created." if language == "en" else "ಸಹಾಯ ಟಿಕೆಟ್ ರದ್ದಾಗಿದೆ; ಟಿಕೆಟ್ ರಚಿಸಲಿಲ್ಲ.", "suggestions": []}
        if lowered not in {"confirm", "yes", "ಹೌದು", "ದೃಢೀಕರಿಸಿ"}:
            return {"reply": "Reply “confirm” to create this support ticket or “cancel” to discard it." if language == "en" else "ಟಿಕೆಟ್ ತೆರೆಯಲು “confirm” ಅಥವಾ ರದ್ದುಗೊಳಿಸಲು “cancel” ಎಂದು ಬರೆಯಿರಿ.", "suggestions": ["confirm", "cancel"]}
        attachment = None
        if upload and upload.filename:
            if not allowed_file(upload.filename):
                return {"reply": "Unsupported attachment. Use JPG, PNG, PDF, DOC or DOCX, then confirm again." if language == "en" else "ಬೆಂಬಲಿತವಲ್ಲದ ಫೈಲ್. JPG, PNG, PDF, DOC ಅಥವಾ DOCX ಬಳಸಿ ಮತ್ತೆ ದೃಢೀಕರಿಸಿ.", "suggestions": ["confirm", "cancel"]}
            try:
                attachment = save_upload(upload)
            except ValueError as exc:
                return {"reply": str(exc), "suggestions": []}
        farmer = current_user().farmer
        ticket = SupportTicket(
            ticket_id=f"SUP-{date.today().year}-{secrets.token_hex(4).upper()}",
            farmer_id=farmer.id,
            category=state["category"],
            description=state["description"],
            contact_phone=farmer.user.mobile,
            attachment=attachment,
        )
        db.session.add(ticket)
        db.session.flush()
        notify(farmer.user_id, f"Support ticket {ticket.ticket_id} was created.")
        for admin_user in User.query.filter_by(role="admin", active=True).all():
            notify(admin_user.id, f"New farmer support ticket {ticket.ticket_id}.")
        db.session.commit()
        session.pop("krishimitra_support_state", None)
        return {"reply": f"Support ticket created successfully: {ticket.ticket_id}. An administrator can review and respond to it." if language == "en" else f"ಸಹಾಯ ಟಿಕೆಟ್ ಯಶಸ್ವಿಯಾಗಿ ರಚಿಸಲಾಗಿದೆ: {ticket.ticket_id}. ನಿರ್ವಾಹಕರು ಪರಿಶೀಲಿಸಿ ಉತ್ತರಿಸಬಹುದು.", "suggestions": []}
    session.pop("krishimitra_support_state", None)
    return None


def farmer_assistant_reply(text, language, upload=None):
    """Return a safe response and perform only explicitly confirmed workflows."""
    lang = "kn" if language == "kn" else "en"
    text = (text or "").strip()
    lowered = text.lower()
    if not text and not upload:
        return {"reply": (
            "Namaskara! I’m KrishiMitra AI, your smart farmer assistant. I can help with animal registration, insurance, schemes and your application status."
            if lang == "en" else
            "ನಮಸ್ಕಾರ! ನಾನು ಕೃಷಿಮಿತ್ರ AI, ನಿಮ್ಮ ರೈತ ಸಹಾಯಕ. ಪಶು ನೋಂದಣಿ, ವಿಮೆ, ಯೋಜನೆಗಳು ಮತ್ತು ಅರ್ಜಿ ಸ್ಥಿತಿಯಲ್ಲಿ ಸಹಾಯ ಮಾಡುತ್ತೇನೆ."
        ), "suggestions": ["Register an animal", "Insurance information", "Government schemes", "Track my claim"]}

    support_reply = handle_support_conversation(text, lang, upload)
    if support_reply:
        return support_reply

    workflow = session.get("krishimitra_registration")

    def prompt(step):
        animal_name = workflow.get("animal_type", "animal").lower()
        labels = {
            "en": {
                "animal_type": "Which animal do you want to register? Choose Cow, Ox or Buffalo.",
                "breed": f"Step 1: Enter the {animal_name} breed.",
                "age": "Step 2: Enter the animal’s age (for example, 4 years).",
                "gender": "Step 3: Select gender: Female or Male.",
                "photo": "Step 4: Upload a clear animal photograph using the attachment button, or type “skip”.",
                "marks": "Step 5: Enter the animal’s identification marks, or type “none”.",
                "confirm": "Step 6: Review and confirm this registration:\n"
                           f"Type: {workflow.get('animal_type', 'Not selected')}\nBreed: {workflow.get('breed', 'Not provided')}\n"
                           f"Age: {workflow.get('age', 'Not provided')}\nGender: {workflow.get('gender', 'Not selected')}\n"
                           f"Photo: {'attached' if workflow.get('photograph') else 'not provided'}\n"
                           f"Identification marks: {workflow.get('identification_marks', 'Not provided')}\n"
                           "Reply “confirm” to save, or “cancel” to discard.",
            },
            "kn": {
                "animal_type": "ಯಾವ ಪಶುವನ್ನು ನೋಂದಾಯಿಸಲು ಬಯಸುತ್ತೀರಿ? ಹಸು, ಎತ್ತು ಅಥವಾ ಎಮ್ಮೆ ಆಯ್ಕೆಮಾಡಿ.",
                "breed": f"ಹಂತ 1: {workflow.get('animal_type', 'ಪಶು')} ತಳಿಯನ್ನು ನಮೂದಿಸಿ.",
                "age": "ಹಂತ 2: ಪಶುವಿನ ವಯಸ್ಸನ್ನು ನಮೂದಿಸಿ (ಉದಾ: 4 ವರ್ಷ).",
                "gender": "ಹಂತ 3: ಲಿಂಗ ಆಯ್ಕೆಮಾಡಿ: ಹೆಣ್ಣು ಅಥವಾ ಗಂಡು.",
                "photo": "ಹಂತ 4: ಅಟ್ಯಾಚ್ ಬಟನ್ ಮೂಲಕ ಪಶುವಿನ ಫೋಟೋ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ ಅಥವಾ “skip” ಎಂದು ಬರೆಯಿರಿ.",
                "marks": "ಹಂತ 5: ಪಶುವಿನ ಗುರುತುಗಳನ್ನು ನಮೂದಿಸಿ ಅಥವಾ “none” ಎಂದು ಬರೆಯಿರಿ.",
                "confirm": "ಹಂತ 6: ನೋಂದಣಿ ವಿವರಗಳನ್ನು ಪರಿಶೀಲಿಸಿ ಮತ್ತು ದೃಢೀಕರಿಸಿ:\n"
                           f"ಪ್ರಕಾರ: {workflow.get('animal_type', 'ಆಯ್ಕೆಯಾಗಿಲ್ಲ')}\nತಳಿ: {workflow.get('breed', 'ನಮೂದಿಸಿಲ್ಲ')}\n"
                           f"ವಯಸ್ಸು: {workflow.get('age', 'ನಮೂದಿಸಿಲ್ಲ')}\nಲಿಂಗ: {workflow.get('gender', 'ಆಯ್ಕೆಯಾಗಿಲ್ಲ')}\n"
                           f"ಫೋಟೋ: {'ಲಗತ್ತಿಸಲಾಗಿದೆ' if workflow.get('photograph') else 'ನೀಡಿಲ್ಲ'}\n"
                           f"ಗುರುತುಗಳು: {workflow.get('identification_marks', 'ನಮೂದಿಸಿಲ್ಲ')}\n"
                           "ಉಳಿಸಲು “confirm” ಅಥವಾ ರದ್ದುಗೊಳಿಸಲು “cancel” ಎಂದು ಬರೆಯಿರಿ.",
            },
        }
        return labels[lang][step]

    if lowered in {"cancel", "stop", "ರದ್ದು", "ಬೇಡ"}:
        session.pop("krishimitra_registration", None)
        return {"reply": "The current registration was cancelled. No animal was saved." if lang == "en" else "ಪ್ರಸ್ತುತ ನೋಂದಣಿ ರದ್ದಾಗಿದೆ. ಯಾವುದೇ ಪಶುವನ್ನು ಉಳಿಸಲಾಗಿಲ್ಲ.", "suggestions": []}

    if workflow:
        step = workflow["step"]
        if step == "animal_type":
            animal_type = parse_animal_type(text)
            if not animal_type:
                return {"reply": prompt(step), "suggestions": ["Cow", "Ox", "Buffalo"]}
            workflow = {"animal_type": animal_type, "step": "breed"}
        elif step == "breed":
            if not text or len(text) > 100:
                return {"reply": prompt(step), "suggestions": []}
            workflow.update(breed=text, step="age")
        elif step == "age":
            if not text or len(text) > 30:
                return {"reply": prompt(step), "suggestions": []}
            workflow.update(age=text, step="gender")
        elif step == "gender":
            gender = parse_gender(text)
            if not gender:
                return {"reply": prompt(step), "suggestions": ["Female", "Male"]}
            workflow.update(gender=gender, step="photo")
        elif step == "photo":
            if upload and upload.filename:
                extension = upload.filename.rsplit(".", 1)[-1].lower() if "." in upload.filename else ""
                if upload.mimetype not in {"image/jpeg", "image/png"} or extension not in {"jpg", "jpeg", "png"}:
                    return {"reply": "Please attach a JPG or PNG photograph, or type “skip”." if lang == "en" else "JPG ಅಥವಾ PNG ಫೋಟೋ ಲಗತ್ತಿಸಿ ಅಥವಾ “skip” ಎಂದು ಬರೆಯಿರಿ.", "suggestions": ["skip"]}
                try:
                    workflow["photograph"] = save_upload(upload)
                except ValueError as exc:
                    return {"reply": str(exc), "suggestions": []}
            elif lowered not in {"skip", "none", "ಬಿಡಿ"}:
                return {"reply": prompt(step), "suggestions": ["skip"]}
            workflow["step"] = "marks"
        elif step == "marks":
            if not text or len(text) > 255:
                return {"reply": prompt(step), "suggestions": ["none"]}
            workflow.update(identification_marks="Not provided" if lowered in {"none", "skip", "ಇಲ್ಲ"} else text, step="confirm")
        elif step == "confirm":
            if lowered not in {"confirm", "yes", "ಹೌದು", "ದೃಢೀಕರಿಸಿ"}:
                return {"reply": prompt(step), "suggestions": ["confirm", "cancel"]}
            farmer = current_user().farmer
            animal = Animal(
                animal_id=generate_animal_id(workflow["animal_type"]),
                farmer_id=farmer.id,
                animal_type=workflow["animal_type"],
                breed=workflow["breed"],
                age=workflow["age"],
                gender=workflow["gender"],
                identification_marks=workflow["identification_marks"],
                photograph=workflow.get("photograph"),
            )
            db.session.add(animal)
            db.session.flush()
            notify(current_user().id, f"Animal {animal.animal_id} was registered successfully.")
            db.session.commit()
            animal_id, animal_code = animal.id, animal.animal_id
            session.pop("krishimitra_registration", None)
            reply = (f"Registration saved successfully. Your Animal ID is {animal_code}. View details: "
                     f"{url_for('animal_details', animal_id=animal_id)}")
            return {"reply": reply, "suggestions": ["Register another animal", "Check my Animal IDs"]}
        session["krishimitra_registration"] = workflow
        return {"reply": prompt(workflow["step"]), "suggestions": step_suggestions(workflow["step"])}

    if is_emergency_request(lowered):
        return {"reply": (
            "I can’t diagnose an animal. For a serious illness, injury, breathing difficulty or emergency, contact a qualified veterinary doctor or your nearest veterinary hospital immediately."
            if lang == "en" else
            "ನಾನು ಪಶುವಿನ ರೋಗನಿರ್ಣಯ ಮಾಡಲು ಸಾಧ್ಯವಿಲ್ಲ. ಗಂಭೀರ ಅನಾರೋಗ್ಯ, ಗಾಯ, ಉಸಿರಾಟದ ತೊಂದರೆ ಅಥವಾ ತುರ್ತು ಪರಿಸ್ಥಿತಿಯಲ್ಲಿ ತಕ್ಷಣ ಅರ್ಹ ಪಶುವೈದ್ಯರನ್ನು ಅಥವಾ ಹತ್ತಿರದ ಪಶುವೈದ್ಯಕೀಯ ಆಸ್ಪತ್ರೆಗೆ ಸಂಪರ್ಕಿಸಿ."
        ), "suggestions": []}

    category = classify_farmer_question(lowered)
    if category and is_issue_query(lowered):
        session["krishimitra_support_state"] = {
            "category": category,
            "issue": text[:1000],
            "step": "feedback",
        }
        return {
            "reply": troubleshooting_reply(category, lang),
            "suggestions": ["Yes", "No"] if lang == "en" else ["ಹೌದು", "ಇಲ್ಲ"],
            "category": category,
        }

    if is_status_request(lowered):
        return farmer_status_response(current_user().farmer.id, lowered, lang)

    if category == "Farmer Registration Issues":
        return {
            "reply": (
                "Farmer accounts are created on the registration page: " + url_for("farmer_register")
                if lang == "en" else
                "ರೈತ ಖಾತೆಯನ್ನು ನೋಂದಣಿ ಪುಟದಲ್ಲಿ ರಚಿಸಬಹುದು: " + url_for("farmer_register")
            ),
            "suggestions": [],
        }

    if is_registration_request(lowered) and category in {None, "Animal Registration Issues"}:
        animal_type = parse_animal_type(text)
        workflow = {"step": "breed"}
        if animal_type:
            workflow["animal_type"] = animal_type
        else:
            workflow["step"] = "animal_type"
        session["krishimitra_registration"] = workflow
        greeting = "Welcome! I’ll guide you through animal registration one step at a time.\n" if lang == "en" else "ಸ್ವಾಗತ! ಪಶು ನೋಂದಣಿಯನ್ನು ಹಂತ ಹಂತವಾಗಿ ಮಾಡೋಣ.\n"
        return {"reply": greeting + prompt(workflow["step"]), "suggestions": step_suggestions(workflow["step"])}

    if is_insurance_request(lowered):
        policies = InsurancePolicy.query.filter_by(active=True).all()
        if not policies:
            detail = "No active insurance policy is currently listed. Please contact the administrator."
        else:
            detail = "\n".join(
                f"• {policy.name}: coverage ₹{policy.coverage_amount:,.0f}; premium ₹{policy.premium_amount:,.2f}. "
                "Detailed exclusions are not configured in this demo; ask the provider for full policy terms before applying."
                for policy in policies
            )
        subtitle = ("A farmer can apply for an animal they have registered. Subsidy is not assumed: "
                    "no verified subsidy rule is configured for automatic calculation. Use the existing form: ")
        if lang == "kn":
            subtitle = ("ನೋಂದಾಯಿಸಿದ ಪಶುವಿಗೆ ಅರ್ಜಿ ಸಲ್ಲಿಸಿ. ದೃಢೀಕೃತ ಸಬ್ಸಿಡಿ ನಿಯಮಗಳು ಇಲ್ಲದ ಕಾರಣ ಯಾವುದೇ ಸಬ್ಸಿಡಿ ಮೊತ್ತವನ್ನು ಊಹಿಸಲಾಗುವುದಿಲ್ಲ. ಅರ್ಜಿ ನಮೂನೆ: ")
        return {"reply": detail + "\n" + subtitle + url_for("insurance_apply"), "suggestions": ["Calculate premium", "My insurance status"]}

    if "premium" in lowered or "ಪ್ರೀಮಿಯಂ" in lowered or "ಕಂತು" in lowered:
        return {"reply": "The current premium and coverage are shown from active policy records. No verified subsidy rule is configured, so the estimate does not include subsidy. Apply at " + url_for("insurance_apply"), "suggestions": ["Insurance policies"]}

    if is_claim_request(lowered):
        message = (
            "To submit a claim: select an approved policy and registered animal, verify its Animal ID, enter the incident date and claim type, describe what happened, attach supporting evidence, then submit. You can start here: "
            if lang == "en" else
            "ಕ್ಲೇಮ್ ಸಲ್ಲಿಸಲು: ಅನುಮೋದಿತ ಪಾಲಿಸಿ ಮತ್ತು ನೋಂದಾಯಿತ ಪಶುವನ್ನು ಆಯ್ಕೆಮಾಡಿ, Animal ID ಪರಿಶೀಲಿಸಿ, ಘಟನೆ ದಿನಾಂಕ ಮತ್ತು ಕ್ಲೇಮ್ ಪ್ರಕಾರ ನಮೂದಿಸಿ, ವಿವರಿಸಿ, ದಾಖಲೆಗಳನ್ನು ಲಗತ್ತಿಸಿ ಸಲ್ಲಿಸಿ. ಇಲ್ಲಿ ಪ್ರಾರಂಭಿಸಿ: "
        )
        return {"reply": message + url_for("claim_new"), "suggestions": ["Track my claim", "Required documents"]}

    if is_scheme_request(lowered):
        schemes = GovernmentScheme.query.filter_by(active=True).all()
        if not schemes:
            return {"reply": "No scheme information is currently configured. Please check the official Department of Animal Husbandry portal or your district office.", "suggestions": []}
        details = "\n".join(
            f"• {scheme.name} ({scheme.category}): {scheme.description or ''} Eligibility: {scheme.eligibility or 'Check official guidelines.'} Benefits: {scheme.benefits or 'Check official guidelines.'} Documents: {scheme.documents or 'Check official guidelines.'} Availability: {scheme.availability or 'Check official portal.'} {scheme.official_link or ''}"
            for scheme in schemes
        )
        return {"reply": details + "\nThese programs do not all provide insurance or cash subsidies. Verify current rules with the official source.", "suggestions": ["Check subsidy information"]}

    if "document" in lowered or "ದಾಖಲೆ" in lowered:
        return {"reply": "For a claim, keep your policy details, Animal ID, incident details/date and supporting photographs or documents ready. The insurer or administrator may request additional documents.", "suggestions": ["Submit a claim", "Track my claim"]}

    model_reply = configured_model_reply(text, lang)
    if model_reply:
        return {"reply": model_reply, "suggestions": ["Register an animal", "Insurance information", "Track my claim"]}
    return {"reply": (
        "I can help with animal registration, insurance applications, government schemes, claims and your application status. What would you like to do?"
        if lang == "en" else
        "ಪಶು ನೋಂದಣಿ, ವಿಮೆ, ಸರ್ಕಾರಿ ಯೋಜನೆಗಳು, ಕ್ಲೇಮ್ ಮತ್ತು ಅರ್ಜಿ ಸ್ಥಿತಿಯಲ್ಲಿ ಸಹಾಯ ಮಾಡುತ್ತೇನೆ. ನಿಮಗೆ ಯಾವ ಸಹಾಯ ಬೇಕು?"
    ), "suggestions": ["Register an animal", "Insurance information", "Government schemes", "Track my claim"]}


def parse_animal_type(text):
    lowered = text.lower()
    if "buffalo" in lowered or "ಎಮ್ಮೆ" in text:
        return "Buffalo"
    if "ox" in lowered or "ಎತ್ತು" in text:
        return "Ox"
    if "cow" in lowered or "ಹಸು" in text:
        return "Cow"
    return None


def parse_gender(text):
    lowered = text.lower()
    if lowered in {"female", "ಹೆಣ್ಣು"}:
        return "Female"
    if lowered in {"male", "ಗಂಡು"}:
        return "Male"
    return None


def step_suggestions(step):
    return {
        "animal_type": ["Cow", "Ox", "Buffalo"],
        "gender": ["Female", "Male"],
        "photo": ["skip"],
        "marks": ["none"],
        "confirm": ["confirm", "cancel"],
    }.get(step, [])


def is_registration_request(text):
    return any(word in text for word in ("register", "registration", "add animal", "ನೋಂದಣಿ", "ನೋಂದಾಯಿಸ", "ಪಶು ಸೇರಿಸ"))


def is_insurance_request(text):
    return any(word in text for word in ("insurance", "insure", "ವಿಮೆ", "ಪಾಲಿಸಿ"))


def is_claim_request(text):
    return any(word in text for word in ("claim", " ಕ್ಲೇಮ್", "ಕ್ಲೇಮ್", "ಹಕ್ಕು"))


def is_scheme_request(text):
    return any(word in text for word in ("scheme", "nlm", "lhdcp", "gokul", "kcc", "ಯೋಜನೆ", "ಸಬ್ಸಿಡಿ"))


def is_emergency_request(text):
    return any(word in text for word in ("emergency", "serious", "urgent", "not breathing", "bleeding", "ತುರ್ತು", "ಗಂಭೀರ", "ಉಸಿರಾಟ"))


def is_status_request(text):
    direct_status = any(word in text for word in (
        "status", "where is", "check my", "approved", "animal id", "documents pending",
        "application status", "assigned doctor", "doctor assigned", "find my doctor",
        "find my assigned", "has doctor submitted", "has my doctor", "is my doctor",
        "did my doctor", "report submitted", "payment status", "ಸ್ಥಿತಿ", "ಅನುಮೋದನೆ",
        "ಗುರುತು ಸಂಖ್ಯೆ", "ದಾಖಲೆ",
    ))
    doctor_tracking = any(word in text for word in ("doctor", "veterinary", "veterinarian", "vet", "ವೈದ್ಯ")) and any(
        word in text for word in ("assigned", "visit", "contact", "report", "submitted", "who", "ಯಾರು", "ಭೇಟಿ")
    )
    report_tracking = "report" in text and any(word in text for word in ("submit", "sent", "uploaded"))
    return direct_status or doctor_tracking or report_tracking


def farmer_status_response(farmer_id, text, language):
    lang = "kn" if language == "kn" else "en"
    animal_id_query = any(word in text for word in ("animal id", "ಗುರುತು ಸಂಖ್ಯೆ"))
    claim_query = any(word in text for word in ("claim", "ಕ್ಲೇಮ್", "ಅನುಮೋದನೆ", "doctor", "veterinary", "veterinarian", "vet", "visit", "inspection", "report", "ವೈದ್ಯ", "ವರದಿ", "ಭೇಟಿ"))
    if "ticket" in text or "ಟಿಕೆಟ್" in text:
        tickets = SupportTicket.query.filter_by(farmer_id=farmer_id).order_by(SupportTicket.created_at.desc()).limit(10).all()
        if not tickets:
            return {"reply": "No support tickets are recorded for your account." if lang == "en" else "ನಿಮ್ಮ ಖಾತೆಯಲ್ಲಿ ಸಹಾಯ ಟಿಕೆಟ್‌ಗಳಿಲ್ಲ.", "suggestions": []}
        lines = [f"• {ticket.ticket_id}: {ticket.status}" +
                 (f" — Admin reply: {ticket.admin_response}" if ticket.admin_response else "")
                 for ticket in tickets]
        return {"reply": ("Your support ticket status:\n" if lang == "en" else "ನಿಮ್ಮ ಸಹಾಯ ಟಿಕೆಟ್ ಸ್ಥಿತಿ:\n") + "\n".join(lines), "suggestions": []}
    if any(word in text for word in ("animal registration", "animal register", "ಪಶು ನೋಂದಣಿ")):
        animals = Animal.query.filter_by(farmer_id=farmer_id).order_by(Animal.id.desc()).limit(10).all()
        if not animals:
            return {"reply": "No animal registrations are recorded for your account." if lang == "en" else "ನಿಮ್ಮ ಖಾತೆಯಲ್ಲಿ ಪಶು ನೋಂದಣಿಗಳಿಲ್ಲ.", "suggestions": ["Register an animal"]}
        lines = [f"• {animal.animal_id}: {animal.animal_type}, {animal.breed or 'breed not recorded'}" for animal in animals]
        return {"reply": ("Your saved animal registrations:\n" if lang == "en" else "ಉಳಿಸಿದ ಪಶು ನೋಂದಣಿಗಳು:\n") + "\n".join(lines), "suggestions": []}
    if "farmer registration" in text or "ರೈತ ನೋಂದಣಿ" in text or ("registration" in text and "animal" not in text):
        farmer = db.session.get(Farmer, farmer_id)
        return {"reply": f"Your farmer account is registered for {farmer.village}, {farmer.district}. Sign-in is required to use this assistant." if lang == "en" else f"ನಿಮ್ಮ ರೈತ ಖಾತೆ {farmer.village}, {farmer.district} ಗಾಗಿ ನೋಂದಾಯಿಸಲಾಗಿದೆ. ಸಹಾಯಕ ಬಳಸಲು ಲಾಗಿನ್ ಅಗತ್ಯ.", "suggestions": []}
    if animal_id_query:
        animals = Animal.query.filter_by(farmer_id=farmer_id).order_by(Animal.id.desc()).limit(10).all()
        if not animals:
            return {"reply": "No animals are registered in your account yet." if lang == "en" else "ನಿಮ್ಮ ಖಾತೆಯಲ್ಲಿ ಇನ್ನೂ ಪಶುಗಳು ನೋಂದಾಯಿಸಿಲ್ಲ.", "suggestions": ["Register an animal"]}
        listing = "\n".join(f"• {animal.animal_id} — {animal.animal_type}, {animal.breed or 'breed not recorded'}" for animal in animals)
        return {"reply": ("Your registered Animal IDs:\n" if lang == "en" else "ನಿಮ್ಮ ಪಶು ಗುರುತು ಸಂಖ್ಯೆಗಳು:\n") + listing, "suggestions": []}
    if any(word in text for word in ("scheme", "subsidy", "ಯೋಜನೆ", "ಸಬ್ಸಿಡಿ")):
        applications = SchemeApplication.query.filter_by(farmer_id=farmer_id).order_by(SchemeApplication.created_at.desc()).all()
        if not applications:
            return {"reply": "No government scheme applications are recorded for your account." if lang == "en" else "ನಿಮ್ಮ ಖಾತೆಯಲ್ಲಿ ಸರ್ಕಾರಿ ಯೋಜನೆ ಅರ್ಜಿಗಳಿಲ್ಲ.", "suggestions": ["Government schemes"]}
        lines = [f"• {item.scheme.name}: {item.status}" for item in applications]
        return {"reply": ("Your scheme application status:\n" if lang == "en" else "ನಿಮ್ಮ ಯೋಜನೆ ಅರ್ಜಿ ಸ್ಥಿತಿ:\n") + "\n".join(lines), "suggestions": []}
    if claim_query or any(word in text for word in ("payment", "settlement", "ಪಾವತಿ")):
        claims = InsuranceClaim.query.filter_by(farmer_id=farmer_id).order_by(InsuranceClaim.created_at.desc()).limit(10).all()
        if not claims:
            return {"reply": "No claims are recorded for your account." if lang == "en" else "ನಿಮ್ಮ ಖಾತೆಯಲ್ಲಿ ಕ್ಲೇಮ್‌ಗಳಿಲ್ಲ.", "suggestions": ["Submit a claim"]}
        lines = []
        for claim in claims:
            assignment = DoctorAssignment.query.filter_by(claim_id=claim.id).first()
            report = VeterinaryReport.query.filter_by(claim_id=claim.id, status="Submitted").order_by(VeterinaryReport.submitted_at.desc()).first()
            payment = Payment.query.filter_by(claim_id=claim.id).first()
            doctor_info = ""
            if assignment:
                doctor_info = f"; doctor {assignment.doctor.user.name} ({assignment.status}), contact {assignment.doctor.user.mobile}"
            report_info = "; veterinary report submitted" if report else "; veterinary report not submitted"
            payment_info = f"; payment {payment.status}" if payment else ""
            lines.append(f"• {claim.claim_id}: {claim.status}{doctor_info}{report_info}{payment_info}")
        return {"reply": ("Your claim status:\n" if lang == "en" else "ನಿಮ್ಮ ಕ್ಲೇಮ್ ಸ್ಥಿತಿ:\n") + "\n".join(lines), "suggestions": []}
    if ("documents pending" in text or "ದಾಖಲೆ" in text) and not claim_query:
        claims = InsuranceClaim.query.filter_by(farmer_id=farmer_id).order_by(InsuranceClaim.created_at.desc()).limit(10).all()
        if not claims:
            return {"reply": "No claim is recorded, so there are no claim documents pending in the system." if lang == "en" else "ಕ್ಲೇಮ್ ದಾಖಲಾಗಿಲ್ಲ; ಆದ್ದರಿಂದ ವ್ಯವಸ್ಥೆಯಲ್ಲಿ ಬಾಕಿ ದಾಖಲೆಗಳಿಲ್ಲ.", "suggestions": ["Submit a claim"]}
        lines = []
        for claim in claims:
            evidence_count = ClaimEvidence.query.filter_by(claim_id=claim.id).count()
            report = VeterinaryReport.query.filter_by(claim_id=claim.id, status="Submitted").first()
            missing = []
            if not evidence_count:
                missing.append("supporting evidence")
            if claim.status not in {"Claim Submitted", "Approved", "Rejected", "Payment processed"} and not report:
                missing.append("submitted veterinary report")
            lines.append(f"• {claim.claim_id}: " + (", ".join(missing) if missing else "no missing claim evidence recorded"))
        return {"reply": ("Recorded document status:\n" if lang == "en" else "ದಾಖಲೆ ಸ್ಥಿತಿ:\n") + "\n".join(lines) + "\nThe insurer/admin may request other documents.", "suggestions": []}
    applications = AnimalInsurance.query.filter_by(farmer_id=farmer_id).order_by(AnimalInsurance.created_at.desc()).limit(10).all()
    if applications:
        lines = [f"• {app.policy_number} for {app.animal.animal_id}: {app.status}" +
                 (f" (Reason: {app.rejection_reason})" if app.rejection_reason else "")
                 for app in applications]
        return {"reply": ("Your insurance applications:\n" if lang == "en" else "ನಿಮ್ಮ ವಿಮಾ ಅರ್ಜಿಗಳು:\n") + "\n".join(lines), "suggestions": []}
    return {"reply": "No insurance applications are recorded for your account." if lang == "en" else "ನಿಮ್ಮ ಖಾತೆಯಲ್ಲಿ ವಿಮಾ ಅರ್ಜಿಗಳಿಲ್ಲ.", "suggestions": ["Apply for insurance"]}


def configured_model_reply(message, language):
    endpoint = app.config["CHATBOT_API_URL"]
    model = app.config["CHATBOT_MODEL"]
    if not endpoint or not model:
        return None
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": (
                "You are KrishiMitra AI, a farmer-friendly livestock assistant. "
                "Reply in " + ("Kannada" if language == "kn" else "English") + ". "
                "Do not invent insurance policies, scheme rules, subsidy amounts, application status or official links. "
                "Never diagnose serious animal illness; direct emergencies to a qualified veterinarian. "
                "Do not approve claims or sanction payments. For database status questions, say to use the authenticated status feature."
            )},
            {"role": "user", "content": redact_personal_data(message[:1200])},
        ],
        "temperature": 0.2,
        "max_tokens": 220,
    }
    request_data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    api_key = app.config["CHATBOT_API_KEY"]
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(endpoint, data=request_data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            result = json.loads(response.read(64000).decode("utf-8"))
        answer = result["choices"][0]["message"]["content"].strip()
        return answer[:2000] if answer else None
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        app.logger.warning("KrishiMitra configured model request failed: %s", exc)
        return None


def redact_personal_data(message):
    message = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "[email]", message)
    message = re.sub(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)", "[phone]", message)
    message = re.sub(r"(?<!\d)\d{12}(?!\d)", "[identity number]", message)
    return message


def localize_suggestions(items, language):
    if language != "kn":
        return items
    translations = {
        "Register an animal": "ಪಶು ನೋಂದಣಿ",
        "Register another animal": "ಇನ್ನೊಂದು ಪಶು ನೋಂದಾಯಿಸಿ",
        "Insurance information": "ವಿಮೆ ಮಾಹಿತಿ",
        "Government schemes": "ಸರ್ಕಾರಿ ಯೋಜನೆಗಳು",
        "Track my claim": "ನನ್ನ ಕ್ಲೇಮ್ ಸ್ಥಿತಿ",
        "Check my Animal IDs": "ನನ್ನ ಪಶು ಗುರುತು ಸಂಖ್ಯೆ",
        "Calculate premium": "ಪ್ರೀಮಿಯಂ ಲೆಕ್ಕ",
        "My insurance status": "ನನ್ನ ವಿಮಾ ಸ್ಥಿತಿ",
        "Insurance policies": "ವಿಮಾ ಪಾಲಿಸಿಗಳು",
        "Check subsidy information": "ಸಬ್ಸಿಡಿ ಮಾಹಿತಿ",
        "Submit a claim": "ಕ್ಲೇಮ್ ಸಲ್ಲಿಸಿ",
        "Required documents": "ಅಗತ್ಯ ದಾಖಲೆಗಳು",
        "Apply for insurance": "ವಿಮೆಗೆ ಅರ್ಜಿ ಸಲ್ಲಿಸಿ",
        "Cow": "ಹಸು",
        "Ox": "ಎತ್ತು",
        "Buffalo": "ಎಮ್ಮೆ",
        "Female": "ಹೆಣ್ಣು",
        "Male": "ಗಂಡು",
        "skip": "ಬಿಡಿ",
        "none": "ಇಲ್ಲ",
    }
    return [translations.get(item, item) for item in items]


def haversine(lat1, lon1, lat2, lon2):
    if None in (lat1, lon1, lat2, lon2):
        return None
    radius = 6371
    dlat, dlon = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return round(2 * radius * asin(sqrt(a)), 2)


@app.context_processor
def inject_globals():
    user = current_user()
    unread = Notification.query.filter_by(user_id=user.id, read=False).count() if user else 0
    return {"current_user": user, "unread_notifications": unread}


@app.route("/")
def home():
    schemes = GovernmentScheme.query.filter_by(active=True).limit(4).all()
    policies = InsurancePolicy.query.filter_by(active=True).limit(3).all()
    return render_template("home.html", schemes=schemes, policies=policies)


@app.route("/login", methods=["GET", "POST"])
@app.route("/login/<role>", methods=["GET", "POST"])
def login(role=None):
    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter(
            (User.email == identifier.lower()) | (User.mobile == identifier)
        ).first()
        if not user or not check_password_hash(user.password_hash, password):
            flash("Invalid login credentials.", "danger")
        elif role and user.role.lower() != role.lower():
            flash("Please use the login page for your account role.", "danger")
        elif not user.active:
            flash("This account is inactive.", "danger")
        else:
            session.clear()
            session["user_id"] = user.id
            session["role"] = user.role
            flash("Login successful.", "success")
            return redirect(url_for(f"{user.role}_dashboard"))
    return render_template("login.html", role=role)


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))


@app.route("/auth/google")
def google_login():
    if not app.config["GOOGLE_CLIENT_ID"] or not app.config["GOOGLE_CLIENT_SECRET"]:
        flash("Google login is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET.", "warning")
        return redirect(url_for("login"))
    return oauth.google.authorize_redirect(url_for("google_callback", _external=True))


@app.route("/auth/google/callback")
def google_callback():
    try:
        token = oauth.google.authorize_access_token()
        user_info = token.get("userinfo")
        if not user_info:
            user_info_response = oauth.google.get("userinfo")
            user_info = user_info_response.json()
    except Exception:
        flash("Google authentication failed. Please try again.", "danger")
        return redirect(url_for("login"))

    email = (user_info.get("email") or "").strip().lower()
    if not email or not user_info.get("email_verified", False):
        flash("A verified Google email address is required.", "danger")
        return redirect(url_for("login"))

    user = User.query.filter_by(email=email).first()
    if user:
        if not user.active:
            flash("This account is inactive.", "danger")
            return redirect(url_for("login"))
        session.clear()
        session["user_id"] = user.id
        session["role"] = user.role
        flash("Login successful.", "success")
        return redirect(url_for(f"{user.role}_dashboard"))

    session["pending_google"] = {
        "name": (user_info.get("name") or email.split("@")[0]).strip(),
        "email": email,
    }
    flash("Google verified your account. Complete your farmer details to register.", "info")
    return redirect(url_for("farmer_register"))


@app.route("/profile", methods=["GET", "POST"])
@login_required("farmer", "doctor", "admin")
def profile():
    user = current_user()
    if request.method == "POST":
        image = request.files.get("profile_picture")
        if not image or not image.filename:
            flash("Choose a profile picture to upload.", "warning")
            return redirect(url_for("profile"))
        extension = image.filename.rsplit(".", 1)[-1].lower() if "." in image.filename else ""
        if extension not in {"jpg", "jpeg", "png"} or image.mimetype not in {"image/jpeg", "image/png"}:
            flash("Profile pictures must be JPG or PNG images.", "danger")
            return redirect(url_for("profile"))
        image_data = image.stream.read(5 * 1024 * 1024 + 1)
        if len(image_data) > 5 * 1024 * 1024:
            flash("Profile pictures must be 5 MB or smaller.", "danger")
            return redirect(url_for("profile"))
        image.stream.seek(0)
        previous_picture = user.profile_picture
        try:
            user.profile_picture = save_upload(image)
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("profile"))
        db.session.commit()
        if previous_picture:
            previous_path = os.path.join(app.config["UPLOAD_FOLDER"], os.path.basename(previous_picture))
            if os.path.isfile(previous_path):
                os.remove(previous_path)
        flash("Profile picture updated.", "success")
        return redirect(url_for("profile"))
    return render_template("profile.html", user=user)


@app.route("/register/farmer", methods=["GET", "POST"])
def farmer_register():
    google_pending = session.get("pending_google")
    if request.method == "POST":
        email = (google_pending["email"] if google_pending else request.form["email"].strip()).lower()
        mobile = request.form["mobile"].strip()
        if User.query.filter((User.email == email) | (User.mobile == mobile)).first():
            flash("An account already exists with this email or mobile number.", "danger")
            return redirect(url_for("farmer_register"))
        password = request.form.get("password", "")
        password_hash = generate_password_hash(password) if password else generate_password_hash(secrets.token_urlsafe(32))
        user = User(
            name=request.form["name"].strip(), mobile=mobile, email=email,
            password_hash=password_hash, role="farmer",
        )
        db.session.add(user)
        db.session.flush()
        aadhaar = request.form.get("aadhaar", "").strip()
        masked = f"XXXX-XXXX-{aadhaar[-4:]}" if len(aadhaar) >= 4 else None
        db.session.add(Farmer(
            user_id=user.id, aadhaar_masked=masked,
            address=request.form["address"], village=request.form["village"],
            taluk=request.form["taluk"], district=request.form["district"],
            state=request.form.get("state", "Karnataka"),
            latitude=float(request.form["latitude"]) if request.form.get("latitude") else None,
            longitude=float(request.form["longitude"]) if request.form.get("longitude") else None,
            category=request.form.get("category", "General"),
        ))
        db.session.commit()
        notify(user.id, "Your farmer registration was successful.")
        db.session.commit()
        session.pop("pending_google", None)
        if google_pending:
            session["user_id"] = user.id
            session["role"] = user.role
            flash("Google registration successful.", "success")
            return redirect(url_for("farmer_dashboard"))
        flash("Registration successful. Please log in.", "success")
        return redirect(url_for("login", role="farmer"))
    return render_template("farmer_register.html", google_pending=google_pending)


@app.route("/farmer/dashboard")
@login_required("farmer")
def farmer_dashboard():
    farmer = current_user().farmer
    animals = Animal.query.filter_by(farmer_id=farmer.id).all()
    applications = AnimalInsurance.query.filter_by(farmer_id=farmer.id).all()
    claims = InsuranceClaim.query.filter_by(farmer_id=farmer.id).order_by(InsuranceClaim.created_at.desc()).all()
    notifications = Notification.query.filter_by(user_id=current_user().id).order_by(Notification.created_at.desc()).limit(8).all()
    return render_template("farmer_dashboard.html", farmer=farmer, animals=animals,
                           applications=applications, claims=claims, notifications=notifications)


@app.route("/animals/register", methods=["GET", "POST"])
@login_required("farmer")
def animal_register():
    farmer = current_user().farmer
    if request.method == "POST":
        animal_type = request.form["animal_type"]
        photograph = None
        try:
            photograph = save_upload(request.files.get("photograph"))
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("animal_register"))
        purchase_date = date.fromisoformat(request.form["purchase_date"]) if request.form.get("purchase_date") else None
        animal = Animal(
            animal_id=generate_animal_id(animal_type), farmer_id=farmer.id,
            animal_type=animal_type, breed=request.form.get("breed"),
            age=request.form.get("age"), gender=request.form.get("gender"),
            colour=request.form.get("colour"), identification_marks=request.form.get("identification_marks"),
            purchase_date=purchase_date, health_information=request.form.get("health_information"),
            photograph=photograph,
        )
        db.session.add(animal)
        db.session.flush()
        notify(current_user().id, f"Animal {animal.animal_id} was registered successfully.")
        db.session.commit()
        flash(f"Animal registered. Unique Animal ID: {animal.animal_id}", "success")
        return redirect(url_for("animal_details", animal_id=animal.id))
    return render_template("animal_register.html")


@app.route("/animals/<int:animal_id>")
@login_required("farmer", "admin")
def animal_details(animal_id):
    animal = db.session.get(Animal, animal_id)
    if not animal:
        abort(404)
    if session["role"] == "farmer" and animal.farmer_id != current_user().farmer.id:
        abort(403)
    return render_template("animal_details.html", animal=animal)


@app.route("/insurance/apply", methods=["GET", "POST"])
@login_required("farmer")
def insurance_apply():
    farmer = current_user().farmer
    animals = Animal.query.filter_by(farmer_id=farmer.id).all()
    policies = InsurancePolicy.query.filter_by(active=True).all()
    if request.method == "POST":
        animal = db.session.get(Animal, int(request.form["animal_id"]))
        policy = db.session.get(InsurancePolicy, int(request.form["policy_id"]))
        if not animal or animal.farmer_id != farmer.id or not policy:
            abort(403)
        subsidy = Decimal(request.form.get("subsidy_amount", "0") or "0")
        payable = max(Decimal(policy.premium_amount) - subsidy, Decimal("0"))
        application = AnimalInsurance(
            policy_number=f"POL-{secrets.token_hex(4).upper()}",
            animal_id=animal.id, policy_id=policy.id, farmer_id=farmer.id,
            payable_premium=payable, subsidy_amount=subsidy,
        )
        db.session.add(application)
        db.session.flush()
        notify(current_user().id, f"Insurance application {application.policy_number} submitted.")
        db.session.commit()
        flash("Insurance application submitted.", "success")
        return redirect(url_for("farmer_dashboard"))
    return render_template("insurance_apply.html", animals=animals, policies=policies)


@app.route("/schemes")
@login_required("farmer")
def schemes():
    scheme_list = GovernmentScheme.query.filter_by(active=True).all()
    return render_template("schemes.html", schemes=scheme_list)


@app.route("/schemes/<int:scheme_id>/apply", methods=["POST"])
@login_required("farmer")
def scheme_apply(scheme_id):
    scheme = db.session.get(GovernmentScheme, scheme_id)
    if not scheme:
        abort(404)
    existing = SchemeApplication.query.filter_by(
        farmer_id=current_user().farmer.id, scheme_id=scheme.id
    ).first()
    if not existing:
        db.session.add(SchemeApplication(farmer_id=current_user().farmer.id, scheme_id=scheme.id))
        notify(current_user().id, f"Scheme application for {scheme.name} submitted.")
        db.session.commit()
        flash("Scheme application submitted for verification.", "success")
    else:
        flash("This scheme application is already recorded.", "info")
    return redirect(url_for("schemes"))


@app.route("/subsidy", methods=["GET", "POST"])
@login_required("farmer")
def subsidy():
    result = None
    if request.method == "POST":
        farmer = current_user().farmer
        animal_count = len(farmer.animals)
        category = farmer.category
        district = farmer.district
        result = {
            "status": "Pending verification",
            "message": "Your details match a general screening. Final eligibility and benefit amounts must be verified against current official government guidelines by an administrator.",
            "category": category, "district": district, "animal_count": animal_count,
        }
    return render_template("subsidy.html", result=result)


@app.route("/claims/new", methods=["GET", "POST"])
@login_required("farmer")
def claim_new():
    farmer = current_user().farmer
    applications = AnimalInsurance.query.filter_by(farmer_id=farmer.id, status="Approved").all()
    if request.method == "POST":
        insurance = db.session.get(AnimalInsurance, int(request.form["insurance_id"]))
        if not insurance or insurance.farmer_id != farmer.id or insurance.status != "Approved":
            abort(403)
        incident_date = date.fromisoformat(request.form["incident_date"])
        claim = InsuranceClaim(
            claim_id=f"CLM-{date.today().year}-{secrets.token_hex(4).upper()}",
            insurance_id=insurance.id, farmer_id=farmer.id, incident_date=incident_date,
            claim_type=request.form["claim_type"], description=request.form["description"],
            animal_condition=request.form.get("animal_condition"), location=request.form.get("location"),
            latitude=float(request.form["latitude"]) if request.form.get("latitude") else None,
            longitude=float(request.form["longitude"]) if request.form.get("longitude") else None,
        )
        db.session.add(claim)
        db.session.flush()
        for file_storage in request.files.getlist("evidence"):
            try:
                filename = save_upload(file_storage)
                if filename:
                    db.session.add(ClaimEvidence(claim_id=claim.id, filename=filename))
            except ValueError as exc:
                flash(str(exc), "danger")
        notify(current_user().id, f"Claim {claim.claim_id} submitted.")
        db.session.commit()
        flash(f"Claim submitted: {claim.claim_id}", "success")
        return redirect(url_for("claim_detail", claim_id=claim.id))
    return render_template("claim_new.html", applications=applications)


@app.route("/claims/<int:claim_id>")
@login_required("farmer", "admin", "doctor")
def claim_detail(claim_id):
    claim = db.session.get(InsuranceClaim, claim_id)
    if not claim:
        abort(404)
    if session["role"] == "farmer" and claim.farmer_id != current_user().farmer.id:
        abort(403)
    evidences = ClaimEvidence.query.filter_by(claim_id=claim.id).all()
    report = VeterinaryReport.query.filter_by(claim_id=claim.id).order_by(VeterinaryReport.id.desc()).first()
    return render_template("claim_detail.html", claim=claim, evidences=evidences, report=report)


@app.route("/doctor/dashboard")
@login_required("doctor")
def doctor_dashboard():
    doctor = current_user().doctor
    assignments = DoctorAssignment.query.filter_by(doctor_id=doctor.id).all()
    drafts = VeterinaryReport.query.filter_by(doctor_id=doctor.id).filter_by(status="Draft").all()
    return render_template("doctor_dashboard.html", assignments=assignments, drafts=drafts)


@app.route("/doctor/inspection/<int:claim_id>", methods=["GET", "POST"])
@login_required("doctor")
def field_inspection(claim_id):
    assignment = DoctorAssignment.query.filter_by(
        claim_id=claim_id, doctor_id=current_user().doctor.id
    ).first()
    if not assignment:
        abort(403)
    report = VeterinaryReport.query.filter_by(claim_id=claim_id, doctor_id=current_user().doctor.id).first()
    if request.method == "POST":
        if not report:
            report = VeterinaryReport(claim_id=claim_id, doctor_id=current_user().doctor.id)
            db.session.add(report)
        report.inspection_date = datetime.now()
        report.latitude = float(request.form["latitude"]) if request.form.get("latitude") else None
        report.longitude = float(request.form["longitude"]) if request.form.get("longitude") else None
        report.animal_verified = "animal_verified" in request.form
        report.identification_verified = "identification_verified" in request.form
        report.health_findings = request.form.get("health_findings")
        report.remarks = request.form.get("remarks")
        report.death_observations = request.form.get("death_observations")
        if request.form.get("action") == "submit":
            report.status = "Submitted"
            report.submitted_at = datetime.utcnow()
            assignment.status = "Report Submitted"
            assignment.claim.status = "Report submitted"
            notify(assignment.claim.farmer.user_id, "Veterinary inspection report submitted.")
        else:
            report.status = "Draft"
            assignment.status = "Draft saved"
        db.session.flush()
        for file_storage in request.files.getlist("evidence"):
            try:
                filename = save_upload(file_storage)
                if filename:
                    db.session.add(InspectionEvidence(report_id=report.id, filename=filename))
            except ValueError as exc:
                flash(str(exc), "danger")
        db.session.commit()
        flash("Inspection report submitted." if report.status == "Submitted" else "Inspection draft saved.", "success")
        return redirect(url_for("doctor_dashboard"))
    claim = db.session.get(InsuranceClaim, claim_id)
    distance = haversine(claim.farmer.latitude, claim.farmer.longitude,
                         report.latitude if report else None, report.longitude if report else None)
    return render_template("field_inspection.html", claim=claim, assignment=assignment, report=report, distance=distance)


@app.route("/admin/dashboard")
@login_required("admin")
def admin_dashboard():
    counts = {
        "farmers": Farmer.query.count(), "animals": Animal.query.count(),
        "applications": AnimalInsurance.query.count(), "policies": InsurancePolicy.query.filter_by(active=True).count(),
        "pending_claims": InsuranceClaim.query.filter(InsuranceClaim.status.notin_(["Approved", "Rejected"])).count(),
        "approved_claims": InsuranceClaim.query.filter_by(status="Approved").count(),
        "rejected_claims": InsuranceClaim.query.filter_by(status="Rejected").count(),
        "doctors": VeterinaryDoctor.query.count(), "scheme_applications": SchemeApplication.query.count(),
        "support_tickets": SupportTicket.query.filter_by(status="Open").count(),
    }
    claims = InsuranceClaim.query.order_by(InsuranceClaim.created_at.desc()).all()
    applications = AnimalInsurance.query.order_by(AnimalInsurance.created_at.desc()).all()
    doctors = VeterinaryDoctor.query.all()
    support_tickets = SupportTicket.query.order_by(SupportTicket.created_at.desc()).all()
    return render_template("admin_dashboard.html", counts=counts, claims=claims,
                           applications=applications, doctors=doctors, support_tickets=support_tickets)


@app.route("/admin/insurance/<int:application_id>/<decision>", methods=["POST"])
@login_required("admin")
def decide_application(application_id, decision):
    application = db.session.get(AnimalInsurance, application_id)
    if not application or decision not in ("Approved", "Rejected"):
        abort(404)
    application.status = decision
    application.rejection_reason = request.form.get("reason") if decision == "Rejected" else None
    notify(application.farmer.user_id, f"Insurance application {application.policy_number} was {decision.lower()}.")
    db.session.commit()
    flash(f"Insurance application {decision.lower()}.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/claims/<int:claim_id>/assign", methods=["POST"])
@login_required("admin")
def assign_claim(claim_id):
    claim = db.session.get(InsuranceClaim, claim_id)
    doctor = db.session.get(VeterinaryDoctor, int(request.form["doctor_id"]))
    if not claim or not doctor:
        abort(404)
    assignment = DoctorAssignment.query.filter_by(claim_id=claim.id).first()
    if assignment:
        assignment.doctor_id = doctor.id
        assignment.status = "Assigned"
    else:
        db.session.add(DoctorAssignment(claim_id=claim.id, doctor_id=doctor.id))
    claim.status = "Doctor assigned"
    notify(doctor.user_id, f"You were assigned claim {claim.claim_id}.")
    notify(claim.farmer.user_id, f"A veterinary doctor was assigned to claim {claim.claim_id}.")
    db.session.commit()
    flash("Veterinary doctor assigned.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/claims/<int:claim_id>/<decision>", methods=["POST"])
@login_required("admin")
def decide_claim(claim_id, decision):
    claim = db.session.get(InsuranceClaim, claim_id)
    if not claim or decision not in ("Approved", "Rejected"):
        abort(404)
    claim.status = decision
    claim.rejection_reason = request.form.get("reason") if decision == "Rejected" else None
    if decision == "Approved":
        claim.approved_amount = Decimal(request.form["approved_amount"])
        payment = Payment.query.filter_by(claim_id=claim.id).first()
        if not payment:
            db.session.add(Payment(claim_id=claim.id, amount=claim.approved_amount))
        else:
            payment.amount = claim.approved_amount
    notify(claim.farmer.user_id, f"Claim {claim.claim_id} was {decision.lower()}.")
    db.session.commit()
    flash(f"Claim {decision.lower()}.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/payments/<int:payment_id>", methods=["POST"])
@login_required("admin")
def payment_update(payment_id):
    payment = db.session.get(Payment, payment_id)
    if not payment:
        abort(404)
    payment.status = request.form["status"]
    payment.transaction_reference = request.form.get("transaction_reference")
    payment.updated_at = datetime.utcnow()
    payment.claim.status = "Payment processed" if payment.status == "Paid" else payment.claim.status
    notify(payment.claim.farmer.user_id, f"Payment status for claim {payment.claim.claim_id}: {payment.status}.")
    db.session.commit()
    flash("Payment status updated.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/support-tickets/<int:ticket_id>/reply", methods=["POST"])
@login_required("admin")
def support_ticket_reply(ticket_id):
    ticket = db.session.get(SupportTicket, ticket_id)
    if not ticket:
        abort(404)
    response_text = request.form.get("admin_response", "").strip()
    status = request.form.get("status", "Open")
    if len(response_text) > 4000 or status not in {"Open", "Resolved"}:
        abort(400)
    ticket.admin_response = response_text or ticket.admin_response
    ticket.status = status
    ticket.updated_at = datetime.utcnow()
    notify(ticket.farmer.user_id, f"Admin updated support ticket {ticket.ticket_id}.")
    db.session.commit()
    flash(f"Support ticket {ticket.ticket_id} updated.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/notifications/read", methods=["POST"])
@login_required()
def read_notifications():
    Notification.query.filter_by(user_id=current_user().id, read=False).update({"read": True})
    db.session.commit()
    return redirect(request.referrer or url_for("farmer_dashboard"))


@app.route("/api/farmer-assistant/chat", methods=["POST"])
@login_required("farmer")
def farmer_assistant_chat():
    if request.is_json:
        payload = request.get_json(silent=True) or {}
        message = payload.get("message", "")
        language = payload.get("language", session.get("krishimitra_language", "en"))
        upload = None
    else:
        message = request.form.get("message", "")
        language = request.form.get("language", session.get("krishimitra_language", "en"))
        upload = request.files.get("photo")
    if not isinstance(message, str) or len(message) > 4000:
        return jsonify({"error": "Message must be 4,000 characters or fewer."}), 400
    if language not in {"en", "kn"}:
        return jsonify({"error": "Choose English or Kannada."}), 400
    session["krishimitra_language"] = language
    result = farmer_assistant_reply(message, language, upload)
    result["suggestions"] = localize_suggestions(result.get("suggestions", []), language)
    return jsonify(result)


@app.route("/uploads/<path:filename>")
@login_required("farmer", "doctor", "admin")
def uploaded_file(filename):
    if session["role"] == "farmer":
        farmer_id = current_user().farmer.id
        owned_profile_picture = current_user().profile_picture == filename
        owned_animal = Animal.query.filter_by(farmer_id=farmer_id, photograph=filename).first()
        owned_claim_evidence = ClaimEvidence.query.join(
            InsuranceClaim, ClaimEvidence.claim_id == InsuranceClaim.id
        ).filter(InsuranceClaim.farmer_id == farmer_id, ClaimEvidence.filename == filename).first()
        owned_report_evidence = InspectionEvidence.query.join(
            VeterinaryReport, InspectionEvidence.report_id == VeterinaryReport.id
        ).join(InsuranceClaim, VeterinaryReport.claim_id == InsuranceClaim.id).filter(
            InsuranceClaim.farmer_id == farmer_id, InspectionEvidence.filename == filename
        ).first()
        owned_ticket_attachment = SupportTicket.query.filter_by(
            farmer_id=farmer_id, attachment=filename
        ).first()
        if not (owned_profile_picture or owned_animal or owned_claim_evidence or owned_report_evidence or owned_ticket_attachment):
            abort(404)
    elif session["role"] == "doctor":
        doctor_id = current_user().doctor.id
        owned_profile_picture = current_user().profile_picture == filename
        owned_report_evidence = InspectionEvidence.query.join(
            VeterinaryReport, InspectionEvidence.report_id == VeterinaryReport.id
        ).filter(VeterinaryReport.doctor_id == doctor_id, InspectionEvidence.filename == filename).first()
        assigned_claim_evidence = ClaimEvidence.query.join(
            InsuranceClaim, ClaimEvidence.claim_id == InsuranceClaim.id
        ).join(DoctorAssignment, DoctorAssignment.claim_id == InsuranceClaim.id).filter(
            DoctorAssignment.doctor_id == doctor_id, ClaimEvidence.filename == filename
        ).first()
        if not (owned_profile_picture or owned_report_evidence or assigned_claim_evidence):
            abort(404)
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)


@app.route("/api/dashboard-stats")
@login_required("admin")
def dashboard_stats():
    return jsonify({
        "farmers": Farmer.query.count(),
        "animals": Animal.query.count(),
        "claims": InsuranceClaim.query.count(),
        "doctors": VeterinaryDoctor.query.count(),
    })


def seed_database():
    db.create_all()
    if User.query.count():
        if not GovernmentScheme.query.filter_by(name="Karnataka Livestock Insurance Programmes").first():
            db.session.add(GovernmentScheme(
                name="Karnataka Livestock Insurance Programmes",
                department="Karnataka Department of Animal Husbandry and Veterinary Services",
                category="Insurance information",
                description="State livestock insurance programme availability and terms can change by year, district and government notification.",
                objectives="Check current livestock insurance notifications and implementation details with the state or district department.",
                eligibility="Not configured here; confirm current eligibility with the district Animal Husbandry office.",
                benefits="No current coverage or subsidy amount is asserted by this demonstration. Confirm official programme terms before applying.",
                documents="Requirements vary by current programme; ask the district office for the current checklist.",
                application_process="Contact the district Animal Husbandry office and follow its current official notification.",
                official_link="https://ahvs.karnataka.gov.in/",
                availability="Current availability must be confirmed with the official department",
            ))
            db.session.commit()
        return

    def add_user(name, mobile, email, password, role):
        user = User(name=name, mobile=mobile, email=email,
                    password_hash=generate_password_hash(password), role=role)
        db.session.add(user)
        db.session.flush()
        return user

    farmer_user = add_user("Ramesh Kumar", "9000000001", "farmer@demo.com", "farmer123", "farmer")
    farmer = Farmer(user_id=farmer_user.id, aadhaar_masked="XXXX-XXXX-4321",
                    address="12, Green Valley Farm", village="Mandya Rural", taluk="Mandya",
                    district="Mandya", state="Karnataka", latitude=12.5218, longitude=76.8951,
                    category="Small and Marginal")
    db.session.add(farmer)

    doctor_user = add_user("Dr. Kavya Rao", "9000000002", "doctor@demo.com", "doctor123", "doctor")
    doctor = VeterinaryDoctor(user_id=doctor_user.id, registration_number="KVS-10452",
                              qualification="BVSc & AH", working_location="Mandya Veterinary Hospital",
                              assigned_district="Mandya")
    db.session.add(doctor)
    add_user("System Administrator", "9000000003", "admin@demo.com", "admin123", "admin")

    db.session.flush()
    animal = Animal(animal_id="LIV-COW-2026-0001", farmer_id=farmer.id,
                    animal_type="Cow", breed="Hallikar", age="4 years", gender="Female",
                    colour="Grey", identification_marks="White patch near left ear",
                    purchase_date=date(2025, 2, 12), health_information="Vaccinations current")
    db.session.add(animal)
    db.session.flush()

    policy = InsurancePolicy(name="Livestock Protection Basic",
                             provider="Demonstration Insurance Provider",
                             coverage_amount=Decimal("75000"), premium_amount=Decimal("2400"),
                             description="Coverage for insured livestock losses subject to policy terms.")
    db.session.add(policy)
    db.session.flush()

    application = AnimalInsurance(policy_number="POL-DEMO0001", animal_id=animal.id,
                                  policy_id=policy.id, farmer_id=farmer.id,
                                  payable_premium=Decimal("2400"), subsidy_amount=Decimal("0"),
                                  status="Approved")
    db.session.add(application)
    db.session.flush()

    claim = InsuranceClaim(claim_id="CLM-2026-DEMO01", insurance_id=application.id,
                           farmer_id=farmer.id, incident_date=date(2026, 11, 28),
                           claim_type="Accident", description="Animal injured near the farm entrance.",
                           animal_condition="Injured", location="Green Valley Farm, Mandya",
                           latitude=12.5218, longitude=76.8951, status="Claim Submitted")
    db.session.add(claim)
    db.session.flush()
    db.session.add(DoctorAssignment(claim_id=claim.id, doctor_id=doctor.id, status="Assigned"))

    schemes = [
        GovernmentScheme(name="National Livestock Mission (NLM)",
                         department="Department of Animal Husbandry and Dairying",
                         category="Livestock development",
                         description="Supports sustainable livestock development and entrepreneurship.",
                         objectives="Improve productivity and support livestock value chains.",
                         eligibility="Eligible categories and components are specified in current official guidelines.",
                         benefits="Component-specific assistance; benefits vary and must be checked officially.",
                         documents="Identity proof, address proof, bank details and category documents as applicable.",
                         application_process="Check official portal or district Animal Husbandry department.",
                         official_link="https://nlm.dahd.nic.in/",
                         availability="Check official portal for current availability"),
        GovernmentScheme(name="Livestock Health and Disease Control Programme (LHDCP)",
                         department="Department of Animal Husbandry and Dairying",
                         category="Veterinary services",
                         description="Supports animal health, disease control and vaccination interventions.",
                         objectives="Improve livestock health and reduce disease transmission.",
                         eligibility="Eligibility is determined by implementing authorities and approved programmes.",
                         benefits="Programme-specific veterinary services, not a fixed cash insurance subsidy.",
                         documents="Farm or animal details and identity/address documents where required.",
                         application_process="Contact the district veterinary office.",
                         official_link="https://dahd.nic.in/",
                         availability="Programme may operate through state and district authorities"),
        GovernmentScheme(name="Rashtriya Gokul Mission (RGM)",
                         department="Department of Animal Husbandry and Dairying",
                         category="Breed development",
                         description="Supports conservation and development of indigenous bovine breeds.",
                         objectives="Improve genetic and phenotypic quality of indigenous breeds.",
                         eligibility="Eligibility follows approved project and state guidelines.",
                         benefits="Project-specific breed development support.",
                         documents="Identity, address and livestock records as required.",
                         application_process="Contact the relevant state or district implementing office.",
                         official_link="https://dahd.nic.in/schemes/programmes/rashtriya_gokul_mission",
                         availability="Check official portal for current availability"),
        GovernmentScheme(name="Animal Husbandry Kisan Credit Card (AH-KCC)",
                         department="Department of Animal Husbandry and Dairying",
                         category="Credit facility",
                         description="Provides working capital credit support for animal husbandry and fisheries activities.",
                         objectives="Reduce dependence on informal credit for livestock farming needs.",
                         eligibility="Bank lending eligibility and income criteria apply.",
                         benefits="Credit facility; interest subvention and conditions vary and must be confirmed.",
                         documents="Identity proof, address proof, land and livestock records, and bank requirements.",
                         application_process="Apply through an eligible scheduled bank.",
                         official_link="https://dahd.nic.in/ahd-kcc",
                         availability="Availability is subject to bank and official programme rules"),
        GovernmentScheme(name="Karnataka Livestock Insurance Programmes",
                         department="Karnataka Department of Animal Husbandry and Veterinary Services",
                         category="Insurance information",
                         description="State livestock insurance programme availability and terms can change by year, district and government notification.",
                         objectives="Check current livestock insurance notifications and implementation details with the state or district department.",
                         eligibility="Not configured here; confirm current eligibility with the district Animal Husbandry office.",
                         benefits="No current coverage or subsidy amount is asserted by this demonstration. Confirm official programme terms before applying.",
                         documents="Requirements vary by current programme; ask the district office for the current checklist.",
                         application_process="Contact the district Animal Husbandry office and follow its current official notification.",
                         official_link="https://ahvs.karnataka.gov.in/",
                         availability="Current availability must be confirmed with the official department"),
    ]
    db.session.add_all(schemes)
    db.session.commit()


@app.cli.command("seed")
def seed_command():
    seed_database()
    print("Database initialized with demonstration data.")


@app.route("/health")
def health():
    db.session.execute(text("SELECT 1"))
    return jsonify({"status": "healthy"})


with app.app_context():
    db.create_all()
    user_columns = {column["name"] for column in inspect(db.engine).get_columns("users")}
    if "profile_picture" not in user_columns:
        db.session.execute(text("ALTER TABLE users ADD COLUMN profile_picture VARCHAR(255)"))
        db.session.commit()
    seed_database()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
