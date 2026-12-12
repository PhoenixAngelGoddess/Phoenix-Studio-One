"""Every unittest run uses disposable settings, including source-directory runs."""
import os
import tempfile
RUNTIME = tempfile.TemporaryDirectory(prefix='dafeiyu-tests-')
os.environ['DAFEIYU_DATA_DIR'] = RUNTIME.name
