CREATE DATABASE demo;
CREATE USER 'sentinel_restore'@'%' IDENTIFIED BY 'lab-restore-fictional';
GRANT ALL PRIVILEGES ON demo.* TO 'sentinel_restore'@'%';
