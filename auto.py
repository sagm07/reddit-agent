"""Make the agent run by itself on Windows: a scheduled task, and starting the model when needed."""
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from xml.sax.saxutils import escape

TASK_NAME = "FlurroLeadAgent"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def server_up(config):
    parts = urllib.parse.urlsplit(config["model_url"])
    try:
        urllib.request.urlopen(f"{parts.scheme}://{parts.netloc}/api/version", timeout=5).close()
        return True
    except OSError:
        return False


def ensure_model_server(config, up=server_up, start=subprocess.Popen, pause=time.sleep):
    """Start Ollama if it isn't running. Returns whether it answers."""
    if up(config):
        return True
    try:
        start(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except OSError as exc:
        print(f"Could not start Ollama: {exc}")
        return False
    for _ in range(30):
        pause(2)
        if up(config):
            return True
    return False


def task_xml(python, script, hours, now=None):
    start = ((now or datetime.now()) + timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%S")
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Looks for Flurro leads and drafts replies. Never posts.</Description></RegistrationInfo>
  <Triggers>
    <TimeTrigger>
      <Repetition><Interval>PT{int(hours)}H</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>
      <StartBoundary>{start}</StartBoundary>
      <Enabled>true</Enabled>
    </TimeTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>
    <Enabled>true</Enabled>
    <ExecutionTimeLimit>PT2H</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(str(python))}</Command>
      <Arguments>{escape(f'"{script}" run --auto')}</Arguments>
      <WorkingDirectory>{escape(str(pathlib.PurePath(script).parent))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def schedule(script, hours, run=subprocess.run):
    """Register the Windows task. Returns True if Windows accepted it."""
    # pythonw runs without opening a black window every few hours.
    python = pathlib.Path(sys.executable)
    windowless = python.with_name("pythonw.exe")
    if windowless.exists():
        python = windowless
    with tempfile.TemporaryDirectory() as folder:
        xml = pathlib.Path(folder) / "task.xml"
        xml.write_text(task_xml(python, script, hours), encoding="utf-16")
        return run(["schtasks", "/Create", "/TN", TASK_NAME, "/XML", str(xml), "/F"]).returncode == 0


def unschedule(run=subprocess.run):
    return run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"]).returncode == 0


def show(path):
    """Open the leads file so new leads aren't missed."""
    if os.name == "nt":
        subprocess.Popen(["notepad", str(path)])
