USE demo;
CREATE TABLE customers (id INT PRIMARY KEY, name VARCHAR(100) NOT NULL) ENGINE=InnoDB;
CREATE TABLE orders (id INT PRIMARY KEY, customer_id INT NOT NULL, amount DECIMAL(10,2), FOREIGN KEY(customer_id) REFERENCES customers(id)) ENGINE=InnoDB;
CREATE TABLE audit (id INT AUTO_INCREMENT PRIMARY KEY, message VARCHAR(200)) ENGINE=InnoDB;
CREATE VIEW customer_totals AS SELECT c.id, c.name, COALESCE(SUM(o.amount),0) AS total FROM customers c LEFT JOIN orders o ON c.id=o.customer_id GROUP BY c.id,c.name;
DELIMITER //
CREATE TRIGGER order_audit AFTER INSERT ON orders FOR EACH ROW BEGIN INSERT INTO audit(message) VALUES(CONCAT('order:', NEW.id)); END//
CREATE PROCEDURE order_count() READS SQL DATA BEGIN SELECT COUNT(*) AS total FROM orders; END//
CREATE EVENT daily_audit ON SCHEDULE EVERY 1 DAY DISABLE DO INSERT INTO audit(message) VALUES('scheduled')//
DELIMITER ;
INSERT INTO customers VALUES(1,'Cliente ficticio A'),(2,'Cliente ficticio B');
INSERT INTO orders VALUES(1,1,12.50),(2,1,20.00),(3,2,7.25);
CREATE USER 'sentinel_backup'@'%' IDENTIFIED BY 'lab-backup-fictional';
GRANT SELECT, SHOW VIEW, TRIGGER, EVENT ON demo.* TO 'sentinel_backup'@'%';
GRANT SHOW CREATE ROUTINE ON demo.* TO 'sentinel_backup'@'%';
