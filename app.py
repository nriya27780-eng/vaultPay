from flask import Flask, render_template, request, jsonify, send_from_directory
from werkzeug.utils import secure_filename
from pathlib import Path
import sqlite3, uuid, os
from datetime import datetime

BASE = Path(__file__).resolve().parent
DB = BASE / 'vaultpay.db'
UPLOAD_DIR = BASE / 'uploads'
UPLOAD_DIR.mkdir(exist_ok=True)
ALLOWED_EXTENSIONS = {'pdf','doc','docx','txt','png','jpg','jpeg','webp','gif','xlsx','xls','csv','ppt','pptx','zip','mp3','wav','mp4','mov'}
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 20 * 1024 * 1024
app.config['UPLOAD_FOLDER'] = str(UPLOAD_DIR)


def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


def init_db():
    with db() as con:
        con.executescript('''
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL,
          phone TEXT NOT NULL UNIQUE,
          balance INTEGER NOT NULL DEFAULT 150000
        );
        CREATE TABLE IF NOT EXISTS folders (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS files (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          original_name TEXT NOT NULL,
          stored_name TEXT NOT NULL,
          size INTEGER NOT NULL,
          folder_id INTEGER,
          deleted INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL,
          FOREIGN KEY(folder_id) REFERENCES folders(id)
        );
        CREATE TABLE IF NOT EXISTS transactions (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          kind TEXT NOT NULL,
          amount INTEGER NOT NULL,
          from_phone TEXT,
          to_phone TEXT,
          status TEXT NOT NULL,
          note TEXT,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS products (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          title TEXT NOT NULL,
          description TEXT,
          price INTEGER NOT NULL,
          file_id INTEGER NOT NULL,
          seller_phone TEXT NOT NULL,
          active INTEGER NOT NULL DEFAULT 1,
          FOREIGN KEY(file_id) REFERENCES files(id)
        );
        CREATE TABLE IF NOT EXISTS purchases (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          product_id INTEGER NOT NULL,
          buyer_phone TEXT NOT NULL,
          amount INTEGER NOT NULL,
          created_at TEXT NOT NULL,
          UNIQUE(product_id, buyer_phone),
          FOREIGN KEY(product_id) REFERENCES products(id)
        );
        CREATE TABLE IF NOT EXISTS bills (
          id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, total INTEGER NOT NULL,
          created_by TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS bill_shares (
          id INTEGER PRIMARY KEY AUTOINCREMENT, bill_id INTEGER NOT NULL, phone TEXT NOT NULL,
          amount INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'Pending',
          FOREIGN KEY(bill_id) REFERENCES bills(id) ON DELETE CASCADE
        );
        ''')
        con.execute("INSERT OR IGNORE INTO users(name, phone, balance) VALUES('Demo User','9876543210',150000)")
        con.execute("INSERT OR IGNORE INTO users(name, phone, balance) VALUES('Demo Friend','9123456780',50000)")
        con.execute("INSERT OR IGNORE INTO folders(name, created_at) VALUES('Personal',?)", (datetime.now().isoformat(timespec='seconds'),))
        con.execute("INSERT OR IGNORE INTO folders(name, created_at) VALUES('Study',?)", (datetime.now().isoformat(timespec='seconds'),))
        # Seed one sample listing from the demo friend so the purchase flow can be tested.
        sample_path = UPLOAD_DIR / 'sample_exam_notes.txt'
        if not sample_path.exists():
            sample_path.write_text('VaultPay sample marketplace document. Replace this with your own demo content.', encoding='utf-8')
        sample = con.execute("SELECT id FROM files WHERE stored_name='sample_exam_notes.txt'").fetchone()
        if not sample:
            cur = con.execute('INSERT INTO files(original_name,stored_name,size,folder_id,created_at) VALUES(?,?,?,?,?)',
                              ('Sample Exam Notes.txt','sample_exam_notes.txt',sample_path.stat().st_size,None,datetime.now().isoformat(timespec='seconds')))
            sample_file_id = cur.lastrowid
        else:
            sample_file_id = sample['id']
        con.execute("INSERT OR IGNORE INTO products(title,description,price,file_id,seller_phone) VALUES(?,?,?,?,?)",
                    ('Sample Exam Notes','A sample document to demonstrate pay-to-unlock.',15000,sample_file_id,'9123456780'))


def rupees(paise):
    return f'₹{paise/100:,.2f}'


def fail(message, status=400):
    return jsonify({'ok': False, 'message': message}), status


@app.get('/')
def home():
    return render_template('index.html')


@app.get('/api/dashboard')
def dashboard():
    with db() as con:
        user = con.execute('SELECT * FROM users WHERE phone=?', ('9876543210',)).fetchone()
        files = con.execute('SELECT COUNT(*) n FROM files WHERE deleted=0').fetchone()['n']
        products = con.execute('SELECT COUNT(*) n FROM products WHERE active=1').fetchone()['n']
        tx = con.execute('SELECT * FROM transactions ORDER BY id DESC LIMIT 5').fetchall()
    return jsonify({'ok': True, 'user': dict(user), 'balance_display': rupees(user['balance']), 'file_count': files, 'product_count': products, 'transactions': [dict(x) for x in tx]})


@app.get('/api/files')
def list_files():
    search = request.args.get('q','').strip().lower()
    file_type = request.args.get('type','').strip().lower()
    sql = '''SELECT f.*, COALESCE(d.name,'My Drive') folder_name FROM files f LEFT JOIN folders d ON d.id=f.folder_id WHERE f.deleted=0'''; args = []
    if search:
        sql += ' AND LOWER(f.original_name) LIKE ?'; args.append(f'%{search}%')
    if file_type:
        sql += " AND LOWER(SUBSTR(f.original_name, INSTR(f.original_name, '.') + 1)) = ?"; args.append(file_type)
    sql += ' ORDER BY f.id DESC'
    with db() as con:
        rows = con.execute(sql, args).fetchall()
    return jsonify({'ok': True, 'files': [dict(r) for r in rows]})


@app.get('/api/trash')
def list_trash():
    with db() as con:
        rows = con.execute('SELECT * FROM files WHERE deleted=1 ORDER BY id DESC').fetchall()
    return jsonify({'ok': True, 'files': [dict(r) for r in rows]})


@app.post('/api/upload')
def upload_file():
    f = request.files.get('file')
    if not f or not f.filename:
        return fail('Choose a file first.')
    original = secure_filename(f.filename)
    ext = original.rsplit('.',1)[-1].lower() if '.' in original else ''
    if ext not in ALLOWED_EXTENSIONS:
        return fail('This file type is not supported in the demo.')
    folder_id = request.form.get('folder_id') or None
    if folder_id:
        try: folder_id = int(folder_id)
        except ValueError: return fail('Invalid folder.')
    stored = f'{uuid.uuid4().hex}_{original}'
    f.save(UPLOAD_DIR / stored)
    with db() as con:
        cur = con.execute('INSERT INTO files(original_name,stored_name,size,folder_id,created_at) VALUES(?,?,?,?,?)',
                          (original, stored, (UPLOAD_DIR/stored).stat().st_size, folder_id, datetime.now().isoformat(timespec='seconds')))
        file_id = cur.lastrowid
    return jsonify({'ok': True, 'message': 'File uploaded.', 'file_id': file_id})


@app.get('/api/download/<int:file_id>')
def download_file(file_id):
    with db() as con:
        row = con.execute('SELECT * FROM files WHERE id=? AND deleted=0', (file_id,)).fetchone()
    if not row: return fail('File not found.', 404)
    return send_from_directory(UPLOAD_DIR, row['stored_name'], as_attachment=True, download_name=row['original_name'])


@app.post('/api/files/<int:file_id>/trash')
def move_to_trash(file_id):
    with db() as con:
        cur = con.execute('UPDATE files SET deleted=1 WHERE id=? AND deleted=0', (file_id,))
    if cur.rowcount == 0: return fail('File not found.', 404)
    return jsonify({'ok': True, 'message': 'Moved to Trash.'})


@app.post('/api/files/<int:file_id>/restore')
def restore_file(file_id):
    with db() as con:
        cur = con.execute('UPDATE files SET deleted=0 WHERE id=? AND deleted=1', (file_id,))
    if cur.rowcount == 0: return fail('File not found in Trash.', 404)
    return jsonify({'ok': True, 'message': 'File restored.'})


@app.delete('/api/files/<int:file_id>')
def delete_forever(file_id):
    with db() as con:
        row = con.execute('SELECT * FROM files WHERE id=? AND deleted=1', (file_id,)).fetchone()
        if not row: return fail('Move the file to Trash before deleting forever.')
        con.execute('DELETE FROM products WHERE file_id=?', (file_id,))
        con.execute('DELETE FROM files WHERE id=?', (file_id,))
    try: (UPLOAD_DIR / row['stored_name']).unlink(missing_ok=True)
    except OSError: pass
    return jsonify({'ok': True, 'message': 'File permanently deleted.'})


@app.post('/api/folders')
def create_folder():
    name = (request.json or {}).get('name','').strip()
    if not name or len(name) > 40: return fail('Folder name must contain 1–40 characters.')
    with db() as con:
        cur = con.execute('INSERT INTO folders(name,created_at) VALUES(?,?)', (name, datetime.now().isoformat(timespec='seconds')))
    return jsonify({'ok': True, 'folder_id': cur.lastrowid, 'message': 'Folder created.'})


@app.get('/api/folders')
def list_folders():
    with db() as con:
        rows = con.execute('SELECT * FROM folders ORDER BY name').fetchall()
    return jsonify({'ok': True, 'folders': [dict(r) for r in rows]})


@app.post('/api/wallet/add')
def add_money():
    data = request.json or {}
    try: amount = int(round(float(data.get('amount',0))*100))
    except (TypeError, ValueError): return fail('Enter a valid amount.')
    if amount < 100 or amount > 10000000: return fail('Add amount must be between ₹1 and ₹1,00,000.')
    with db() as con:
        con.execute('UPDATE users SET balance=balance+? WHERE phone=?', (amount,'9876543210'))
        con.execute('INSERT INTO transactions(kind,amount,from_phone,to_phone,status,note,created_at) VALUES(?,?,?,?,?,?,?)',
                    ('ADD',amount,None,'9876543210','Success','Demo wallet top-up',datetime.now().isoformat(timespec='seconds')))
    return jsonify({'ok': True, 'message': 'Demo money added.'})


@app.post('/api/transfer')
def transfer():
    data = request.json or {}
    phone = ''.join(ch for ch in str(data.get('phone','')) if ch.isdigit())
    try: amount = int(round(float(data.get('amount',0))*100))
    except (TypeError, ValueError): return fail('Enter a valid amount.')
    if len(phone) != 10: return fail('Enter a valid 10-digit phone number.')
    if phone == '9876543210': return fail('You cannot transfer money to yourself.')
    if amount <= 0: return fail('Transfer amount must be greater than zero.')
    with db() as con:
        sender = con.execute('SELECT * FROM users WHERE phone=?',('9876543210',)).fetchone()
        receiver = con.execute('SELECT * FROM users WHERE phone=?',(phone,)).fetchone()
        if not receiver:
            con.execute('INSERT INTO transactions(kind,amount,from_phone,to_phone,status,note,created_at) VALUES(?,?,?,?,?,?,?)',
                        ('TRANSFER',amount,'9876543210',phone,'Failed','Recipient not registered',datetime.now().isoformat(timespec='seconds')))
            return fail('Recipient is not registered. No money was deducted.')
        if amount > sender['balance']:
            con.execute('INSERT INTO transactions(kind,amount,from_phone,to_phone,status,note,created_at) VALUES(?,?,?,?,?,?,?)',
                        ('TRANSFER',amount,'9876543210',phone,'Failed','Insufficient balance',datetime.now().isoformat(timespec='seconds')))
            return fail('Insufficient balance. No money was deducted.')
        con.execute('UPDATE users SET balance=balance-? WHERE phone=?',(amount,'9876543210'))
        con.execute('UPDATE users SET balance=balance+? WHERE phone=?',(amount,phone))
        con.execute('INSERT INTO transactions(kind,amount,from_phone,to_phone,status,note,created_at) VALUES(?,?,?,?,?,?,?)',
                    ('TRANSFER',amount,'9876543210',phone,'Success','P2P transfer',datetime.now().isoformat(timespec='seconds')))
    return jsonify({'ok': True, 'message': f'Transferred {rupees(amount)} successfully.'})


@app.get('/api/transactions')
def transactions():
    status = request.args.get('status','All')
    query = 'SELECT * FROM transactions WHERE from_phone=? OR to_phone=?'
    args = ['9876543210','9876543210']
    if status in ('Success','Failed'):
        query += ' AND status=?'; args.append(status)
    query += ' ORDER BY id DESC LIMIT 100'
    with db() as con: rows = con.execute(query,args).fetchall()
    return jsonify({'ok': True, 'transactions': [dict(r) for r in rows]})


@app.post('/api/marketplace')
def publish_product():
    data = request.json or {}
    title = str(data.get('title','')).strip()
    desc = str(data.get('description','')).strip()
    try: price = int(round(float(data.get('price',0))*100)); file_id = int(data.get('file_id',0))
    except (TypeError, ValueError): return fail('Check the price and file.')
    if not title or price <= 0: return fail('Enter a product name and a price above zero.')
    with db() as con:
        f = con.execute('SELECT id FROM files WHERE id=? AND deleted=0',(file_id,)).fetchone()
        if not f: return fail('Select a file from My Drive.')
        cur = con.execute('INSERT INTO products(title,description,price,file_id,seller_phone) VALUES(?,?,?,?,?)',
                          (title,desc,price,file_id,'9876543210'))
    return jsonify({'ok': True, 'product_id': cur.lastrowid, 'message': 'Product published.'})


@app.get('/api/marketplace')
def marketplace():
    with db() as con:
        rows = con.execute('''SELECT p.*, f.original_name FROM products p JOIN files f ON f.id=p.file_id WHERE p.active=1 ORDER BY p.id DESC''').fetchall()
    return jsonify({'ok': True, 'products': [dict(r) for r in rows]})


@app.post('/api/marketplace/<int:product_id>/buy')
def buy_product(product_id):
    with db() as con:
        p = con.execute('SELECT * FROM products WHERE id=? AND active=1',(product_id,)).fetchone()
        if not p: return fail('Product not available.',404)
        if p['seller_phone'] == '9876543210': return fail('This is your own listing.')
        already = con.execute('SELECT id FROM purchases WHERE product_id=? AND buyer_phone=?',(product_id,'9876543210')).fetchone()
        if already: return fail('You have already purchased this item.')
        buyer = con.execute('SELECT balance FROM users WHERE phone=?',('9876543210',)).fetchone()
        if buyer['balance'] < p['price']:
            con.execute('INSERT INTO transactions(kind,amount,from_phone,to_phone,status,note,created_at) VALUES(?,?,?,?,?,?,?)',
                        ('PURCHASE',p['price'],'9876543210',p['seller_phone'],'Failed','Insufficient balance',datetime.now().isoformat(timespec='seconds')))
            return fail('Insufficient balance. No money was deducted.')
        con.execute('UPDATE users SET balance=balance-? WHERE phone=?',(p['price'],'9876543210'))
        con.execute('UPDATE users SET balance=balance+? WHERE phone=?',(p['price'],p['seller_phone']))
        con.execute('INSERT INTO purchases(product_id,buyer_phone,amount,created_at) VALUES(?,?,?,?)',
                    (product_id,'9876543210',p['price'],datetime.now().isoformat(timespec='seconds')))
        con.execute('INSERT INTO transactions(kind,amount,from_phone,to_phone,status,note,created_at) VALUES(?,?,?,?,?,?,?)',
                    ('PURCHASE',p['price'],'9876543210',p['seller_phone'],'Success',f"Purchased {p['title']}",datetime.now().isoformat(timespec='seconds')))
    return jsonify({'ok': True, 'message': 'Purchase successful. Find it in Purchased.'})


@app.get('/api/purchased')
def purchased():
    with db() as con:
        rows = con.execute('''SELECT p.title,p.description,p.price,p.file_id,f.original_name,pu.created_at FROM purchases pu JOIN products p ON p.id=pu.product_id JOIN files f ON f.id=p.file_id WHERE pu.buyer_phone=? ORDER BY pu.id DESC''',('9876543210',)).fetchall()
    return jsonify({'ok': True, 'items': [dict(r) for r in rows]})


@app.post('/api/bills')
def create_bill():
    data = request.json or {}
    title = str(data.get('title','')).strip()
    raw_people = data.get('participants', [])
    try: total = int(round(float(data.get('total',0))*100))
    except (TypeError, ValueError): return fail('Enter a valid bill amount.')
    if not title: return fail('Enter a bill title.')
    if total <= 0: return fail('Bill amount must be greater than zero.')
    if not isinstance(raw_people, list): return fail('Participants must be a list of phone numbers.')
    people = ['9876543210']
    for value in raw_people:
        phone = ''.join(ch for ch in str(value) if ch.isdigit())
        if len(phone) != 10: return fail(f'Invalid participant phone number: {value}')
        if phone not in people: people.append(phone)
    if len(people) < 2: return fail('Add at least one other participant to split the bill.')
    with db() as con:
        for phone in people:
            if not con.execute('SELECT 1 FROM users WHERE phone=?',(phone,)).fetchone():
                return fail(f'Participant {phone} is not a registered demo user.')
        cur = con.execute('INSERT INTO bills(title,total,created_by,created_at) VALUES(?,?,?,?)',
                          (title,total,'9876543210',datetime.now().isoformat(timespec='seconds')))
        bill_id = cur.lastrowid
        base, remainder = divmod(total, len(people))
        for index, phone in enumerate(people):
            share = base + (1 if index < remainder else 0)
            con.execute('INSERT INTO bill_shares(bill_id,phone,amount,status) VALUES(?,?,?,?)',
                        (bill_id,phone,share,'You owe' if phone == '9876543210' else 'Pending'))
    return jsonify({'ok': True, 'bill_id': bill_id, 'message': f'Bill created and split equally among {len(people)} people.'})


@app.get('/api/bills')
def list_bills():
    with db() as con:
        bills = con.execute('SELECT * FROM bills ORDER BY id DESC').fetchall()
        result = []
        for bill in bills:
            shares = con.execute('SELECT phone,amount,status FROM bill_shares WHERE bill_id=? ORDER BY id',(bill['id'],)).fetchall()
            result.append({**dict(bill), 'shares':[dict(x) for x in shares]})
    return jsonify({'ok': True, 'bills': result})


@app.post('/api/bills/<int:bill_id>/settle')
def settle_bill_share(bill_id):
    data = request.json or {}
    phone = ''.join(ch for ch in str(data.get('phone','')) if ch.isdigit())
    if len(phone) != 10: return fail('Enter a valid 10-digit phone number.')
    with db() as con:
        cur = con.execute("UPDATE bill_shares SET status='Settled' WHERE bill_id=? AND phone=?",(bill_id,phone))
    if cur.rowcount == 0: return fail('Bill share not found.',404)
    return jsonify({'ok': True, 'message': 'Share marked as settled (demo tracking only).'})


@app.get('/api/health')
def health(): return jsonify({'ok': True, 'message': 'VaultPay API is running.'})


@app.errorhandler(413)
def too_large(_): return fail('File is too large. Maximum size is 20 MB.',413)


if __name__ == '__main__':
    init_db()
    app.run(debug=True)
