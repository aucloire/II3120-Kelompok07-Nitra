import subprocess
import sys
from pathlib import Path


def test_registration_invitation_is_registered_in_metadata():
    code = (
        "import app.models; from app.db import Base; "
        "assert 'registration_invitations' in Base.metadata.tables"
    )
    subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
    )
