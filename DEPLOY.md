# Deploying MHC-PMS on PythonAnywhere (free)

1. Push this folder to GitHub (the database file is git-ignored on purpose).
2. PythonAnywhere > Consoles > Bash:
   git clone <your-repo-url> && cd MHC-PMS
   mkvirtualenv mhc --python=python3.11
   pip install -r requirements.txt
   SEED_PASSWORD='choose-a-demo-password' python db_setup.py     # run ONCE
3. Web tab > Add a new web app > Manual configuration > Python 3.11.
   Virtualenv: /home/<user>/.virtualenvs/mhc
4. Open the WSGI configuration file and replace its contents with:
   import sys, os
   path = '/home/<user>/MHC-PMS'
   if path not in sys.path:
       sys.path.insert(0, path)
   os.environ['SECRET_KEY'] = '<paste output of: python -c "import secrets; print(secrets.token_hex(32))">'
   from app import app as application
5. Click Reload. Site: https://<user>.pythonanywhere.com

db_setup.py refuses to overwrite an existing database unless --force is passed.
