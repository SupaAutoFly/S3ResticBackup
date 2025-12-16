# S3ResticBackup: Restic Backup of S3 buckets to S3 storage

This repository defines a Docker image that facilitates the backup of S3
buckets to S3 storage using Restic.

## Features
- **Restic**: Utilizes Restic for efficient and secure backups:
  - Deduplication
  - Compression
  - Client-side Encryption
- **Fully S3**: Supports backing up data *from* S3 buckets *to* S3-compatible
  storage. Source S3 is mounted using TigrisFS. Target S3 is Restic native.
- **Lightweight**: Built on a minimal `python:3-alpine` base image to reduce
  overhead.
- **Easy Configuration**: Simple environment variable configuration for quick
  setup and integration into environments like docker-compose or fly.io.

## Usage
1. **Build the Docker Image**:
   ```shell
   docker build -t s3resticbackup .
   ```
2. **Configure**:
   ```shell
   cp example.env .env
   ```
   Edit the `.env` file to set your source and target S3 configurations,
   including access keys, endpoints, and backup parameters (see below).

3. **Run the Container**:
   ```shell
   docker run --rm --env-file .env --device /dev/fuse:/dev/fuse --cap-add SYS_ADMIN --security-opt apparmor:unconfined s3resticbackup
   ```
   This will perform a single backup run and then quit, backing up the source bucket to each of the target buckets. Elevated privileges are required for TigrisFS/FUSE to mount the S3 buckets.

4. **Scheduling**:
   For regular backups, consider using a cron job or container orchestration.

## Environment Variables
- `BACKUP_LABEL`: Label for the backup (used as restic "host" name).
- `SOURCE_*`: Configuration for the source S3 bucket (endpoint, path, access keys). `SOURCE_PATH` is either `<bucket>` or `<bucket>:<prefix>`.
- `TIGRISFS_EXTRA_ARGS`: (Optional) Extra arguments to pass to `tigrisfs mount`, e.g. `--disable-xattr` (highly recommended, see [example.env](example.env)).
- `TARGETS`: JSON object defining multiple backup targets with their configurations.
- `TARGET_SECRETS`: JSON object containing access keys and restic passphrases for each target.

As Docker does not support multi-line environment variables, the JSON
must be single-line without (outer) quotes.

### Target Configuration
Each target in the `TARGETS` JSON can have the following fields:
- `endpoint`: S3 endpoint URL.
- `path`: Path to the Restic repo, either `<bucket>` or `<bucket>/<path>`.
- `forget`: (Optional) Restic forget options (e.g., `--keep-daily 7 --keep-weekly 4 --keep-monthly 6`). Will not "forget" if omitted.
- `compression`: (Optional) Compression method for Restic (`auto`, `off` or `max`, default is `auto`).

### Target Secret Configuration
Each target in the `TARGET_SECRETS` JSON must have the following fields:
- `access_key_id`: Access key ID for the target S3 storage.
- `secret_access_key`: Secret access key for the target S3 storage.
- `passphrase`: Passphrase for Restic encryption. Keep the restic
   passphrases in a secure place. You could use `openssl rand -base64 64` to
   generate a secure passphrase (remove newlines).

## Restic Key Management
- The first time you run the backup, a new Restic repository will be
  initialized at the target location. This includes generating a new
  encryption key which is stored in the target S3 bucket, encrypted
  with the provided `passphrase`.
- Ensure that the `passphrase` is securely stored, as it is
  required for accessing the backup data.

## Maintenance

Checking backup integrity and freeing up space should be done periodically using
a scheduler of your choice (or your platform).

### Check Backups
You can verify the integrity of the backups by calling `backup.py check`:
  ```shell
  docker run --rm --env-file .env --device /dev/fuse:/dev/fuse --cap-add SYS_ADMIN --security-opt apparmor:unconfined s3resticbackup backup.py check
  ```

### Compact Repositories
Pruning does not actually free up storage, use
  `backup.py prune` to reclaim space:
  ```shell
  docker run --rm --env-file .env --device /dev/fuse:/dev/fuse --cap-add SYS_ADMIN --security-opt apparmor:unconfined s3resticbackup backup.py prune
  ```


## Manual mode
You can run the container in an interactive mode to manually execute
commands. This is useful for maintenance and recovery tasks.

```shell
docker run -it --rm --env-file .env --device /dev/fuse:/dev/fuse --cap-add SYS_ADMIN --security-opt apparmor:unconfined s3resticbackup ash
```

You can then start a manual backup run using:
```shell
backup.py
```

Or, you can manually mount the source S3 bucket using TigrisFS:
```shell
backup.py mount source
ls /data/source
```
and the target repositories using Restic:
```shell
backup.py mount target-first
ls /data/target-first
```
This does not mount the S3 bucket but the Restic repository, so you can browse snapshots and manually restore files if needed.

Or, you can run arbitrary Restic commands against a target repository:
```shell
backup.py restic first snapshots
backup.py restic first ls latest
backup.py restic first restore latest --target /data/restore
```

## fly.io
To run this container on [fly.io](https://fly.io), you will not need the `
--device /dev/fuse:/dev/fuse --cap-add SYS_ADMIN --security-opt
apparmor:unconfined` options because fly.io runs the container as a VM in which
FUSE works out of the box.

## Disclaimer
This project is provided "as is" without any warranties. Use at your own risk.

As of yet, this project has been tested on Linux hosts only. If you use it on
Windows hosts, please let me know how you need to adjust the `docker run`
command to make it work.

