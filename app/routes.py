from pathlib import Path
from datetime import datetime
from functools import wraps
from uuid import uuid4
import csv, io, time
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, current_app, send_file, abort, jsonify
from werkzeug.utils import secure_filename
from . import db
from .models import User, Report
from .ml import analyze_waste

bp = Blueprint('main', __name__)
ALLOWED = {'png','jpg','jpeg','webp'}

def logged_in(): return User.query.get(session.get('user_id')) if session.get('user_id') else None
def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not logged_in(): flash('Please sign in to continue.', 'warning'); return redirect(url_for('main.login'))
        return fn(*a, **kw)
    return wrapper
def admin_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        u=logged_in()
        if not u or not u.is_admin: abort(403)
        return fn(*a, **kw)
    return wrapper

def save_image(file, prefix):
    if not file or not file.filename: return None
    ext=file.filename.rsplit('.',1)[-1].lower()
    if ext not in ALLOWED: raise ValueError('Please upload a JPG, PNG or WEBP image.')
    name=f'{prefix}_{uuid4().hex}.{ext}'
    file.save(Path(current_app.config['UPLOAD_FOLDER'])/name)
    return name

@bp.app_context_processor
def inject_globals():
    u = logged_in()
    road_new = 0
    if u and u.is_admin:
        from road_damage import db as road_db
        road_new = road_db.status_counts()['new']
    return {'road_new': road_new, 'current_user': u, 'ycdc_lat': current_app.config['YCDC_LAT'], 'ycdc_lng': current_app.config['YCDC_LNG']}

@bp.route('/')
def index(): return render_template('index.html')

def validate_email_address(email):
    """Validate email syntax and common domain mistakes without claiming inbox ownership."""
    import re
    email = email.strip().lower()
    if len(email) > 254 or email.count('@') != 1:
        return False, 'Enter a valid email address, for example name@gmail.com.'
    local, domain = email.rsplit('@', 1)
    if (not local or len(local) > 64 or local.startswith('.') or local.endswith('.')
            or '..' in local or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+", local)):
        return False, 'The email name before @ is not valid.'
    if not domain or '.' not in domain or len(domain) > 253:
        return False, 'Enter a complete email domain, such as gmail.com.'
    labels = domain.split('.')
    if any(not label or len(label) > 63 or label.startswith('-') or label.endswith('-')
           or not re.fullmatch(r'[A-Za-z0-9-]+', label) for label in labels):
        return False, 'The email domain is not valid. Check the spelling after @.'
    common_typos = {'gmail.con', 'gmai.com', 'gmial.com', 'gmail.co', 'yahoo.con', 'outlook.con'}
    if domain in common_typos:
        return False, f"The email domain '{domain}' looks misspelled. Please check it."
    return True, ''


def validate_strong_password(password, username='', email=''):
    """Return a user-readable reason when the password does not meet policy."""
    import re
    if len(password) < 10:
        return 'Password must contain at least 10 characters.'
    if len(password) > 128:
        return 'Password must be 128 characters or fewer.'
    if any(ch.isspace() for ch in password):
        return 'Password cannot contain spaces.'
    if not re.search(r'[A-Z]', password):
        return 'Add at least one uppercase letter (A–Z).'
    if not re.search(r'[a-z]', password):
        return 'Add at least one lowercase letter (a–z).'
    if not re.search(r'\d', password):
        return 'Add at least one number (0–9).'
    if not re.search(r'[^A-Za-z0-9]', password):
        return 'Add at least one special character, such as ! @ # or $.'
    if username and username.lower() in password.lower():
        return 'Do not include your username in your password.'
    email_name = email.split('@', 1)[0].lower() if email else ''
    if len(email_name) >= 3 and email_name in password.lower():
        return 'Do not include your email name in your password.'
    return ''


@bp.route('/register', methods=['GET', 'POST'])
def register():
    if logged_in():
        return redirect(url_for('main.dashboard'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')

        if not username or len(username) < 3 or len(username) > 30:
            flash('Username must be between 3 and 30 characters.', 'danger')
        elif not all(ch.isalnum() or ch in '._-' for ch in username):
            flash('Username may contain only letters, numbers, dots, underscores and hyphens.', 'danger')
        else:
            email_ok, email_error = validate_email_address(email)
            password_error = validate_strong_password(password, username, email)
            if not email_ok:
                flash(email_error, 'danger')
            elif User.query.filter_by(email=email).first():
                flash('This email address is already registered. Sign in or use another email.', 'danger')
            elif User.query.filter_by(username=username).first():
                flash('This username is already taken. Please choose another one.', 'danger')
            elif password_error:
                flash(password_error, 'danger')
            elif password != confirm_password:
                flash('The password confirmation does not match. Please enter it again.', 'danger')
            else:
                user = User(username=username, email=email, is_admin=False)
                user.set_password(password)
                db.session.add(user)
                try:
                    db.session.commit()
                except Exception:
                    db.session.rollback()
                    flash('We could not create your account. Please check your details and try again.', 'danger')
                else:
                    session.clear()
                    session['user_id'] = user.id
                    flash('Your account has been created successfully.', 'success')
                    return redirect(url_for('main.dashboard'))
    return render_template('auth.html', mode='register')


@bp.route('/login', methods=['GET', 'POST'])
def login():
    if logged_in():
        user = logged_in()
        return redirect(url_for('main.admin_dashboard' if user.is_admin else 'main.dashboard'))
    if request.method == 'POST':
        identifier = request.form.get('identifier', '').strip()
        password = request.form.get('password', '')
        user = User.query.filter((User.username == identifier) | (User.email == identifier.lower())).first() if identifier else None
        if user and not user.is_admin and user.check_password(password):
            session.clear()
            session['user_id'] = user.id
            return redirect(url_for('main.dashboard'))
        flash('Sign-in failed. Check your username/email and password, then try again.', 'danger')
    return render_template('auth.html', mode='login')


@bp.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if logged_in() and logged_in().is_admin:
        return redirect(url_for('main.admin_dashboard'))
    if request.method == 'POST':
        identifier = request.form.get('identifier', '').strip()
        password = request.form.get('password', '')
        user = User.query.filter((User.username == identifier) | (User.email == identifier.lower())).first() if identifier else None
        if user and user.is_admin and user.check_password(password):
            session.clear()
            session['user_id'] = user.id
            return redirect(url_for('main.admin_dashboard'))
        flash('Administrator sign-in failed. Check your admin username/email and password.', 'danger')
    return render_template('auth.html', mode='admin')

@bp.route('/logout')
def logout(): session.clear(); return redirect(url_for('main.index'))

@bp.route('/dashboard')
@login_required
def dashboard():
    u=logged_in()
    if u.is_admin: return redirect(url_for('main.admin_dashboard'))
    from road_damage import db as road_db
    from road_damage.routes import PUBLIC_STATUS
    road=road_db.user_reports(u.id)
    for r in road: r['public_status']=PUBLIC_STATUS.get(r['status'],'Pending review')
    return render_template('dashboard.html', reports=Report.query.filter_by(user_id=u.id).order_by(Report.created_at.desc()).all(), road_reports=road)

@bp.route('/report/waste', methods=['GET','POST'])
@login_required
def waste_report():
    if logged_in().is_admin:
        flash('Admins review reports and do not submit citizen reports.','warning'); return redirect(url_for('main.admin_dashboard'))
    if request.method=='POST':
        if (request.content_length or 0) > 12 * 1024 * 1024:
            flash('The image is too large (maximum 12 MB).','danger'); return redirect(url_for('main.waste_report'))
        try:
            complaint=request.form.get('complaint','').strip()
            if not complaint: raise ValueError('Please describe the waste issue.')
            img=save_image(request.files.get('image'),'waste')
            if not img: raise ValueError('Please attach a waste image.')
            lat=request.form.get('latitude','').strip(); lng=request.form.get('longitude','').strip()
            lat=float(lat) if lat else None; lng=float(lng) if lng else None
            location=request.form.get('location_text','').strip()
            report=Report(user_id=logged_in().id, category='waste', name=request.form.get('name','').strip() or None, complaint=complaint, image=img, location_text=location, latitude=lat, longitude=lng)
            db.session.add(report)
            # Persist the citizen's report immediately. Do not keep a SQLite
            # write transaction open while Roboflow/YOLO performs slow inference.
            db.session.commit()
            report_id = report.id

            result_dir = Path(current_app.instance_path) / 'private_results'
            result_dir.mkdir(parents=True, exist_ok=True)
            result_path = result_dir / f'waste_mask_{report_id}.jpg'
            bin_model_path = Path(current_app.root_path).parent / current_app.config['WASTE_BIN_MODEL_PATH']
            pile_model_path = Path(current_app.root_path).parent / current_app.config['WASTE_PILE_MODEL_PATH']
            result = analyze_waste(
                Path(current_app.config['UPLOAD_FOLDER']) / img,
                result_path, bin_model_path, pile_model_path
            )
            if result.get('available'):
                report.result_image = result_path.name
                report.area_percent = result['area_percent']
                report.waste_bin_area_percent = result['waste_bin_area_percent']
                report.waste_pile_area_percent = result['waste_pile_area_percent']
                report.mask_pixels = result['mask_pixels']
                counts = result.get('detection_counts', {})
                report.detection_summary = (
                    f"Roboflow: verified | Waste_Bin: {counts.get('Waste_Bin', 0)} "
                    f"({report.waste_bin_area_percent:.2f}%) | Waste_Pile: "
                    f"{counts.get('Waste_Pile', 0)} ({report.waste_pile_area_percent:.2f}%)"
                )
                report.priority = result['priority']
                report.status = 'AI analysed'
                flash('Roboflow verified the image and both segmentation models completed.', 'success')
            elif result.get('rejected'):
                report.detection_summary = result.get('message', 'Image rejected: no waste detected.')
                report.priority = 'Rejected'
                report.status = 'Rejected'
                flash('This image was rejected because Roboflow did not detect supported waste. Segmentation was not run.', 'warning')
            else:
                report.detection_summary = result.get('message', 'AI analysis unavailable.')
                report.priority = 'Pending analysis'
                report.status = 'AI verification error'
                flash(result.get('message', 'AI verification failed. Please try again.'), 'danger')
            db.session.commit()
            return redirect(url_for('main.report_detail', report_id=report_id))
        except ValueError as e:
            db.session.rollback()
            flash(str(e),'danger')
        except Exception as e:
            db.session.rollback()
            current_app.logger.exception('Waste report submission failed')
            flash(f'Could not submit report: {e}','danger')
    return render_template('waste_form.html')



@bp.route('/report/<int:report_id>')
@login_required
def report_detail(report_id):
    report = Report.query.get_or_404(report_id)
    user = logged_in()
    if report.user_id != user.id and not user.is_admin:
        abort(403)
    return render_template('report_detail.html', report=report)



@bp.route('/admin/report/<int:report_id>/segmentation')
@admin_required
def admin_segmentation(report_id):
    report = Report.query.get_or_404(report_id)
    if not report.result_image:
        abort(404)
    from flask import send_from_directory
    return send_from_directory(
        Path(current_app.instance_path) / 'private_results',
        report.result_image
    )

@bp.route('/report/road')
@login_required
def road_report():
    # Road reporting now lives in the road_damage blueprint (/road): photo/video + GPS + YOLO analysis.
    return redirect(url_for('road.index'))

_chat_hits = {}
def _chat_allowed(key, limit, window=60):
    now = time.time()
    hits = [t for t in _chat_hits.get(key, []) if now - t < window]
    ok = len(hits) < limit
    if ok: hits.append(now)
    _chat_hits[key] = hits
    return ok

@bp.route('/assistant')
def assistant():
    return render_template('assistant.html')

@bp.route('/assistant/chat', methods=['POST'])
def assistant_chat():
    # open to guests; limited per visitor (12/min) and overall (60/min) to protect the API quota
    u = logged_in()
    who = ('u%s' % u.id) if u else (request.headers.get('CF-Connecting-IP') or request.remote_addr or 'x')
    if not (_chat_allowed(who, 12) and _chat_allowed('ALL', 60)):
        return jsonify(error='rate'), 429
    data = request.get_json(silent=True) or {}
    message = str(data.get('message', '')).strip()
    history = data.get('history') if isinstance(data.get('history'), list) else []
    if not message:
        return jsonify(error='empty'), 400
    if len(message) > 1000:
        return jsonify(error='too_long'), 400
    try:
        from modules.business_assistant import chat_answer
        return jsonify(chat_answer(message, history))
    except Exception:
        current_app.logger.exception('assistant_chat failed')
        return jsonify(error='server'), 500

@bp.route('/admin')
@login_required
@admin_required
def admin_dashboard():
    from road_damage import db as road_db
    reports=Report.query.order_by(Report.created_at.desc()).all()
    return render_template('admin_overview.html', waste=reports[:5], total=len(reports),
        pending=sum(r.status!='Completed' for r in reports), high=sum(r.priority=='High' for r in reports),
        road=road_db.list_reports(None, 5), rc=road_db.status_counts())

@bp.route('/admin/waste')
@login_required
@admin_required
def admin_waste():
    reports=Report.query.order_by(Report.created_at.desc()).all()
    return render_template('admin.html', reports=reports, total=len(reports), pending=sum(r.status!='Completed' for r in reports), high=sum(r.priority=='High' for r in reports))

@bp.route('/admin/report/<int:report_id>', methods=['POST'])
@login_required
@admin_required
def update_report(report_id):
    r=Report.query.get_or_404(report_id); r.status=request.form.get('status','Submitted'); db.session.commit(); flash('Report status updated.','success'); return redirect(url_for('main.admin_waste'))

@bp.route('/admin/export.csv')
@login_required
@admin_required
def export_csv():
    rows=Report.query.order_by(Report.created_at.desc()).all(); out=io.StringIO(); w=csv.writer(out)
    w.writerow(['ID','Type','Name','Complaint','Location','Latitude','Longitude','Area %','Priority','Status','Created'])
    for r in rows: w.writerow([r.id,r.category,r.name,r.complaint,r.location_text,r.latitude,r.longitude,r.area_percent,r.priority,r.status,r.created_at.isoformat()])
    mem=io.BytesIO(out.getvalue().encode('utf-8-sig')); mem.seek(0); return send_file(mem,mimetype='text/csv',as_attachment=True,download_name='civic_reports.csv')
