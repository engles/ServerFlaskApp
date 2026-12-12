"""
WSGI entry point untuk deployment di PythonAnywhere.

Cara pakai di PythonAnywhere (menu Web -> WSGI configuration file):
Ganti `USERNAME_ANDA` sesuai username akun PythonAnywhere Anda, lalu isi file
`/var/www/USERNAME_ANDA_pythonanywhere_com_wsgi.py` dengan:

    import sys
    project_home = '/home/USERNAME_ANDA/python_flask_app'
    if project_home not in sys.path:
        sys.path.insert(0, project_home)

    from wsgi import application  # noqa: E402
"""

import os
import sys

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from app import app as application, init_db  # noqa: E402

init_db()
