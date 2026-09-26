from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
import os

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CREDENTIALS_FILE = os.path.join(BASE_DIR, "credentials", "credentials.json")
TOKEN_FILE = os.path.join(BASE_DIR, "credentials", "token.json")


def authenticate():
    creds = None

    # Reuse an existing login if we already authenticated.
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(
            TOKEN_FILE,
            SCOPES
        )

    # Refresh expired credentials if possible.
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())

    # First-time authentication.
    if not creds or not creds.valid:
        flow = InstalledAppFlow.from_client_secrets_file(
            CREDENTIALS_FILE,
            SCOPES
        )

        creds = flow.run_local_server(port=0)

        with open(TOKEN_FILE, "w") as token:
            token.write(creds.to_json())

    return creds


if __name__ == "__main__":
    print("Starting June Mail Gmail authentication...")

    credentials = authenticate()

    print("Gmail authentication successful!")
    print("June Mail can now read your Gmail.")
