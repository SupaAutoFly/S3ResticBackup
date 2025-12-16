#!/usr/bin/env python3
import os
import pathlib
import subprocess
import json
import pathlib
import sys
import time

class TigrisfsMount:
  def __init__(self, name, path, access_key_id, secret_access_key, endpoint_url):
    for arg in ['path', 'access_key_id', 'secret_access_key', 'endpoint_url']:
      if not locals()[arg]:
        raise ValueError(f"{arg} is required for TigrisFS mount '{name}'.")

    self.name = name
    self.path = path
    self.mountpoint = f'/data/{name}'
    self.mount_source = path
    self.access_key_id = access_key_id
    self.secret_access_key = secret_access_key
    self.endpoint_url = endpoint_url
    self.was_mounted = False

  def is_mounted(self):
    with open('/proc/mounts', 'r') as mounts_file:
      mounts = mounts_file.read()
      return self.mountpoint in mounts

  def __enter__(self):
    if self.is_mounted():
      self.was_mounted = True
      return self
    self.mount()
    return self

  def __exit__(self, exc_type, exc_val, exc_tb):
    if not self.was_mounted:
      self.unmount()
    return False

  def mount(self):
    if self.is_mounted():
      return
    pathlib.Path(self.mountpoint).mkdir(parents=True, exist_ok=True)
    tigrisfs_env = os.environ | {
      'AWS_ENDPOINT_URL': self.endpoint_url,
      'AWS_ACCESS_KEY_ID': self.access_key_id,
      'AWS_SECRET_ACCESS_KEY': self.secret_access_key,
    }
    subprocess.run(
      [ '/usr/local/bin/tigrisfs' ]
      + os.getenv('TIGRISFS_EXTRA_ARGS', '').split() +
      [
        self.mount_source,
        self.mountpoint
      ],
      stdout=subprocess.DEVNULL,
      stderr=subprocess.DEVNULL,
      env=tigrisfs_env,
      check=True,
    )
    while True:
      if self.is_mounted():
        break
      print(f"Waiting for {self.name} to mount...")
      time.sleep(1)

  def unmount(self):
    subprocess.run(['/usr/bin/fusermount3', '-u', self.mountpoint], check=True)
    print(f"Waiting for tigrisfs process to exit...")
    while True:
      try:
        subprocess.run(['pgrep', '-f', f'tigrisfs.*{self.mountpoint}'], check=True, stdout=subprocess.DEVNULL)
      except subprocess.CalledProcessError:
        break
      time.sleep(1)
    print(f"...done.")
    subprocess.run(['/bin/sync'], check=True)

class ResticMount:
  def __init__(self, name, env):
    self.name = name
    self.mountpoint = f'/data/{name}'
    self.env = env
    self.was_mounted = False
    self.mount_pipe = None

  def is_mounted(self):
    with open('/proc/mounts', 'r') as mounts_file:
      mounts = mounts_file.read()
      return self.mountpoint in mounts

  def __enter__(self):
    if self.is_mounted():
      self.was_mounted = True
      return self
    self.mount()
    return self

  def __exit__(self, exc_type, exc_val, exc_tb):
    if not self.was_mounted:
      self.unmount()
    return False

  def mount(self):
    if self.is_mounted():
      return
    pathlib.Path(self.mountpoint).mkdir(parents=True, exist_ok=True)
    self.mount_pipe = subprocess.Popen(
      [
        '/usr/bin/restic',
        'mount',
        self.mountpoint
      ],
      stdout=subprocess.DEVNULL,
      stderr=subprocess.DEVNULL,
      env=self.env,
    )
    while True:
      if self.is_mounted():
        break
      print(f"Waiting for {self.name} to mount...")
      time.sleep(1)

  def unmount(self):
    subprocess.run(['/usr/bin/fusermount3', '-u', self.mountpoint], check=True)
    print(f"Waiting for restic process to exit...")
    while True:
      try:
        subprocess.run(['pgrep', '-f', f'restic.*{self.mountpoint}'], check=True, stdout=subprocess.DEVNULL)
      except subprocess.CalledProcessError:
        break
      time.sleep(1)
    print(f"...done.")
    subprocess.run(['/bin/sync'], check=True)


def is_restic_repo(env):
  try:
    subprocess.run(['/usr/bin/restic', 'cat', 'config'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
  except subprocess.CalledProcessError:
    return False
  return True

def init_restic_repo(env):
  subprocess.run(['/usr/bin/restic', 'init'], env=env, check=True)
  if not is_restic_repo(env):
    raise ValueError(f"Failed to initialize Restic repository at {env['RESTIC_REPOSITORY']}.")

def restic_env(target_name, target_config, target_secrets):
  restic_env = os.environ | {
    'RESTIC_REPOSITORY': f"s3:{target_config['endpoint']}/{target_config['path']}",
    'RESTIC_PASSWORD': target_secrets['passphrase'],
    'RESTIC_COMPRESSION': target_config.get('compression', 'auto'),
    'AWS_ACCESS_KEY_ID': target_secrets['access_key_id'],
    'AWS_SECRET_ACCESS_KEY': target_secrets['secret_access_key'],
  }
  return restic_env

def restic_extra_args():
  args = []
  retry_lock = os.getenv('RESTIC_RETRY_LOCK')
  if retry_lock:
    args += ['--retry-lock', retry_lock]
  return args

def run_backup(backup_label, target_name, target_config, target_secrets):
  passphrase = target_secrets.get('passphrase')
  if not passphrase:
    raise ValueError(f"No restic_passphrase provided for target {target_name}.")

  print(f"Starting backup to {target_name}...")

  env = restic_env(target_name, target_config, target_secrets) | {
    'RESTIC_HOST': backup_label
  }

  if not is_restic_repo(env):
    init_restic_repo(env)

  subprocess.run(['/usr/bin/restic']
    + restic_extra_args()
    + ['backup', '--ignore-inode', '/data/source'], env=env, check=True)

  forget_config = target_config.get('forget', '')
  if forget_config:
      subprocess.run(['/usr/bin/restic']
        + restic_extra_args()
        + ['forget', '-c'] + forget_config.split(), env=env, check=True)

  print(f"Backup to {target_name} completed successfully.")

def run_check(target_name, target_config, target_secrets):
  print(f"Starting repository check for {target_name}...")
  env = restic_env(target_name, target_config, target_secrets)
  if not is_restic_repo(env):
    raise ValueError(f"No restic repository found at {env['RESTIC_REPOSITORY']} for target {target_name}.")

  subprocess.run(['/usr/bin/restic']
    + restic_extra_args()
    + ['check'], env=env, check=True)

  print(f"Repository check for {target_name} completed successfully.")

def run_prune(target_name, target_config, target_secrets):
  print(f"Starting restic prune for {target_name}...")
  env = restic_env(target_name, target_config, target_secrets)

  subprocess.run(['/usr/bin/restic']
    + restic_extra_args()
    + ['prune'], env=env, check=True)

  print(f"Restic prune for {target_name} completed successfully.")

def source_mount():
  return TigrisfsMount(
      'source',
      os.getenv('SOURCE_PATH'),
      access_key_id=os.getenv('SOURCE_ACCESS_KEY_ID'),
      secret_access_key=os.getenv('SOURCE_SECRET_ACCESS_KEY'),
      endpoint_url=os.getenv('SOURCE_ENDPOINT'))

def for_each_target(func):
  targets = json.loads(os.getenv('TARGETS', '{}'))
  target_secrets = json.loads(os.getenv('TARGET_SECRETS', '{}'))

  for target_name, target_config in targets.items():
    secrets = target_secrets.get(target_name, {})
    func(target_name, target_config, secrets)

def run_backups():
  backup_label = os.getenv('BACKUP_LABEL', 'backup')
  with source_mount():
    for_each_target(lambda tn, tc, ts: run_backup(backup_label, tn, tc, ts))

def run_checks():
  for_each_target(run_check)

def run_prunes():
  for_each_target(run_prune)

def mount(name):
  if name == 'source':
    source_mount().mount()
    return
  if not name.startswith('target-'):
    raise ValueError(f"Invalid mount name: {name}. Must be 'source' or 'target-<target_name>'.")
  name = name[len('target-'):]
  if name not in json.loads(os.getenv('TARGETS', '{}')):
    raise ValueError(f"Target '{name}' not found in TARGETS environment variable.")
  target_config = json.loads(os.getenv('TARGETS', '{}')).get(name, {})
  target_secrets = json.loads(os.getenv('TARGET_SECRETS', '{}')).get(name, {})
  env = restic_env(name, target_config, target_secrets)
  ResticMount(f"target-{name}", env).mount()

def restic(args):
  if len(args) < 1:
    print("Usage: backup.py restic <target_name> <restic_args...>")
    sys.exit(1)
  target_name = args[0]
  target_config = json.loads(os.getenv('TARGETS', '{}')).get(target_name, {})
  target_secrets = json.loads(os.getenv('TARGET_SECRETS', '{}')).get(target_name, {})
  env = restic_env(target_name, target_config, target_secrets)
  subprocess.run(['/usr/bin/restic'] + args[1:], env=env, check=True)

if __name__ == "__main__":
  try:
    if len(os.sys.argv) > 1:
      subcommand = os.sys.argv[1]
      if subcommand == 'mount':
        if len(os.sys.argv) < 3:
          print("Usage: backup.py mount [source|target-<target_name>]")
          sys.exit(1)
        mount(os.sys.argv[2])
        sys.exit(0)

      if subcommand == 'check':
        run_checks()
        sys.exit(0)

      if subcommand == 'prune':
        run_prunes()
        sys.exit(0)

      if subcommand == 'restic':
        restic(os.sys.argv[2:])
        sys.exit(0)

      print(f"Unknown subcommand: {subcommand}")
      sys.exit(1)

    run_backups()
  except Exception as e:
    print(f"Error during backup process: {e}")
    sys.exit(1)
  print("All backups completed successfully.")

