from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from . import db

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(160), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    @property
    def role(self): return 'admin' if self.is_admin else 'public'
    def set_password(self, password): self.password_hash = generate_password_hash(password)
    def check_password(self, password): return check_password_hash(self.password_hash, password)

class Report(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    category = db.Column(db.String(30), nullable=False, default='waste')
    name = db.Column(db.String(120))
    complaint = db.Column(db.Text, nullable=False)
    image = db.Column(db.String(255))
    result_image = db.Column(db.String(255))
    location_text = db.Column(db.String(255))
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    area_percent = db.Column(db.Float)
    waste_bin_area_percent = db.Column(db.Float)
    waste_pile_area_percent = db.Column(db.Float)
    mask_pixels = db.Column(db.Integer)
    detection_summary = db.Column(db.Text)
    priority = db.Column(db.String(20), default='Pending analysis')
    status = db.Column(db.String(30), default='Submitted')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User', backref='reports')
