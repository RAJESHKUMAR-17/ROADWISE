# Automated Verification Tests

## Prerequisites
1. MySQL `urban_risk_analytics` initialized/migrated (`python database/migrate_add_public_admin_rbac.py`).
2. Administrator, Traffic Police, and Emergency Services accounts provisioned via `python database/manage_users.py`.
3. FastAPI server running on `http://127.0.0.1:8000` (`uvicorn backend.main:app --host 127.0.0.1 --port 8000`).

## Running Tests (Windows PowerShell)

Set temporary test passwords matching the accounts provisioned in MySQL (never commit real passwords):

```powershell
$env:TEST_POLICE_PW = "<your_police_password>"
$env:TEST_EMS_PW    = "<your_ems_password>"
$env:TEST_ADMIN_PW  = "<your_admin_password>"

python tests\test_prediction_and_pdf.py
python tests\test_rbac_and_admin.py
```
