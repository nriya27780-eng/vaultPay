# VaultPay - Cloud Drive & P2P Wallet (Hackathon Prototype)

A local Flask + SQLite prototype with a responsive HTML/CSS/JavaScript frontend.

## Features
- Upload/download files, create folders, search files, move to Trash, restore, permanently delete.
- Demo wallet with starting balance ₹1,500.00, add-money flow, P2P transfers and Success/Failed history.
- Publish files from Drive to a digital marketplace and purchase with the demo wallet.
- Purchased page and download link.

## Requirements
- Python 3.10 or newer
- VS Code (recommended)

## Run on Windows
1. Extract the ZIP and open the `vaultpay_project` folder in VS Code.
2. Open Terminal > New Terminal.
3. Create a virtual environment:
   `py -m venv venv`
4. Activate it:
   `venv\Scripts\activate`
5. Install dependencies:
   `py -m pip install -r requirements.txt`
6. Start the server:
   `py app.py`
7. Open `http://127.0.0.1:5000` in your browser.

## Demo accounts
- Main account: 9876543210 (₹1,500.00 initial balance)
- Demo recipient: 9123456780 (₹500.00 initial balance)

## Important prototype limitations
- This is a hackathon demonstration, not a production financial service.
- Wallet funds are simulated. There is no bank, UPI, card, or real-money integration.
- No real authentication, identity verification, encryption-at-rest, malware scanning, payment compliance, or multi-user session isolation is implemented.
- The demo uses a fixed main user so judges can test flows quickly.
- Uploaded files are stored locally in `uploads/`; do not upload private or sensitive documents.
- For production, add authentication, authorization, CSRF protection, rate limits, secure cloud object storage, audit logs, database transactions and a regulated payment provider.

## Reset demo data
Stop the server, delete `vaultpay.db` and files inside `uploads/`, then run `py app.py` again.


## New features in this version

### Bill Split
- Create a group bill with a title and total amount.
- Add registered demo participants by phone number (comma-separated).
- The current demo user is included automatically.
- The backend splits the amount equally in paise and distributes any remainder safely.
- View each participant's share and mark a share as settled (demo tracking only; it does not move wallet money).
- Demo registered users: 9876543210 and 9123456780.

### Advanced Drive search
- Search by the full or partial filename.
- Filter by file extension/type.
- Combine filename, file type and folder filters.
- Supported upload types include documents, spreadsheets, presentations, images, audio, video and ZIP files (see `ALLOWED_EXTENSIONS` in `app.py`).

Note: Bill settlement is a tracking feature, not a real payment. Wallet/P2P functions remain simulated.
