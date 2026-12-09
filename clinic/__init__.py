import os
import secrets
from pathlib import Path
from datetime import timedelta
from dotenv import load_dotenv
from flask import Flask, render_template
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import Index, event, inspect, text
from sqlalchemy.engine import Engine
import sqlite3

db = SQLAlchemy()
login = LoginManager()
csrf = CSRFProtect()


@event.listens_for(Engine, 'connect')
def sqlite_setup(connection, _):
    if isinstance(connection, sqlite3.Connection):
        connection.execute('PRAGMA foreign_keys=ON')
        connection.execute('PRAGMA busy_timeout=15000')
        connection.execute('PRAGMA journal_mode=WAL')


def create_app(config=None):
    load_dotenv()
    app = Flask(__name__, instance_relative_config=True)
    Path(app.instance_path).mkdir(exist_ok=True)
    key_file = Path(app.instance_path) / '.secret'
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32), encoding='utf8')
    app.config.update(
        SECRET_KEY=os.getenv('SECRET_KEY') or key_file.read_text(encoding='utf8'),
        SQLALCHEMY_DATABASE_URI=os.getenv('DATABASE_URL', 'sqlite:///medika.db'),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8), MAX_CONTENT_LENGTH=5*1024*1024,
        TEST_CLOCK=False,
    )
    if config:
        app.config.update(config)
    db.init_app(app)
    login.init_app(app)
    csrf.init_app(app)
    login.login_view = 'web.login_page'
    from .models import SupplierPurchase, User
    @login.user_loader
    def load_user(user_id):
        user = db.session.get(User, int(user_id))
        return user if user and user.active else None
    from .routes import web
    app.register_blueprint(web)
    from .services import LABELS, billing_service
    for coverage_type, processor_type in app.config.get('PAYMENT_PROCESSORS', {}).items():
        billing_service.register_processor(coverage_type, processor_type)
    app.jinja_env.globals.update(
        labels=LABELS,
        payment_types=billing_service.supported_coverage_types,
        payment_requires_method=billing_service.processor_requires_method,
    )
    app.jinja_env.filters['rupiah'] = lambda v: 'Rp' + f'{int(v or 0):,}'.replace(',', '.')
    app.jinja_env.filters['coverage_label'] = lambda value: billing_service.supported_coverage_types().get(value, str(value).replace('_', ' ').title())
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(400)
    def error(error):
        return render_template('error.html', error=error), error.code
    @app.after_request
    def headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['Referrer-Policy'] = 'same-origin'
        if response.mimetype in ('text/html', 'application/json'):
            response.headers['Cache-Control'] = 'no-store'
        return response
    with app.app_context():
        db.create_all()
        appointment_columns={column['name'] for column in inspect(db.engine).get_columns('appointment')}
        if 'coverage_type' not in appointment_columns:
            with db.engine.begin() as connection:
                connection.execute(text("ALTER TABLE appointment ADD COLUMN coverage_type VARCHAR(40) NOT NULL DEFAULT 'general'"))
                connection.execute(text("UPDATE appointment SET coverage_type = CASE WHEN insurance = 1 THEN 'bpjs' ELSE 'general' END"))
        if 'sip' not in {column['name'] for column in inspect(db.engine).get_columns('user')}:
            with db.engine.begin() as connection:
                connection.execute(text('ALTER TABLE "user" ADD COLUMN sip VARCHAR(50)'))
        if 'status' not in {column['name'] for column in inspect(db.engine).get_columns('referral')}:
            with db.engine.begin() as connection:
                connection.execute(text("ALTER TABLE referral ADD COLUMN status VARCHAR(24) NOT NULL DEFAULT 'Menunggu TTD'"))
        if 'signed_at' not in {column['name'] for column in inspect(db.engine).get_columns('referral')}:
            with db.engine.begin() as connection:
                connection.execute(text('ALTER TABLE referral ADD COLUMN signed_at DATETIME'))
        if 'rejection_reason' not in {column['name'] for column in inspect(db.engine).get_columns('referral_request')}:
            with db.engine.begin() as connection:
                connection.execute(text("ALTER TABLE referral_request ADD COLUMN rejection_reason TEXT NOT NULL DEFAULT ''"))
        patient_columns={column['name'] for column in inspect(db.engine).get_columns('patient')}
        with db.engine.begin() as connection:
            if 'tempat_lahir' not in patient_columns:
                connection.execute(text('ALTER TABLE patient ADD COLUMN tempat_lahir VARCHAR(100)'))
            if 'foto_ktp' not in patient_columns:
                connection.execute(text('ALTER TABLE patient ADD COLUMN foto_ktp VARCHAR(255)'))
            if 'foto_bpjs' not in patient_columns:
                connection.execute(text('ALTER TABLE patient ADD COLUMN foto_bpjs VARCHAR(255)'))
        sip_index=next((index for index in User.__table__.indexes if index.name=='uq_user_sip'),None)
        if sip_index is None:
            sip_index=Index('uq_user_sip',User.sip,unique=True)
        sip_index.create(bind=db.engine,checkfirst=True)
        from .services import generate_supplier_invoice_number
        for purchase in SupplierPurchase.query.filter(SupplierPurchase.received_at.isnot(None)).all():
            if not (purchase.supplier_invoice or '').strip():
                purchase.supplier_invoice=generate_supplier_invoice_number(purchase.received_at)
        db.session.commit()
    return app
