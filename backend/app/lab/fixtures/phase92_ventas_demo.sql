-- Backup Sentinel Phase 9.2 deterministic, fictitious LOCAL_LAB fixture.
-- Import only into an empty, isolated MariaDB database. No USE or CREATE DATABASE.
SET NAMES utf8mb4;
SET time_zone = '+00:00';

CREATE TABLE clientes (
    id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    nombre VARCHAR(120) NOT NULL,
    email VARCHAR(160) NULL,
    ciudad VARCHAR(80) NOT NULL,
    activo TINYINT(1) NOT NULL DEFAULT 1,
    creado_en DATETIME NOT NULL DEFAULT '2026-01-01 00:00:00',
    PRIMARY KEY (id),
    UNIQUE KEY uq_clientes_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE productos (
    id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    sku VARCHAR(32) NOT NULL,
    nombre VARCHAR(120) NOT NULL,
    precio DECIMAL(10,2) NOT NULL,
    activo TINYINT(1) NOT NULL DEFAULT 1,
    PRIMARY KEY (id),
    UNIQUE KEY uq_productos_sku (sku),
    CONSTRAINT chk_productos_precio CHECK (precio >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE pedidos (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    cliente_id INT UNSIGNED NOT NULL,
    estado ENUM('PENDIENTE','PAGADO','ENVIADO') NOT NULL DEFAULT 'PENDIENTE',
    total DECIMAL(12,2) NOT NULL DEFAULT 0.00,
    fecha DATE NOT NULL,
    creado_en DATETIME NOT NULL DEFAULT '2026-01-01 00:00:00',
    PRIMARY KEY (id),
    KEY ix_pedidos_cliente (cliente_id),
    KEY ix_pedidos_fecha (fecha),
    CONSTRAINT fk_pedidos_cliente FOREIGN KEY (cliente_id) REFERENCES clientes (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE detalle_pedido (
    pedido_id BIGINT UNSIGNED NOT NULL,
    producto_id INT UNSIGNED NOT NULL,
    cantidad INT UNSIGNED NOT NULL,
    precio_unitario DECIMAL(10,2) NOT NULL,
    PRIMARY KEY (pedido_id, producto_id),
    KEY ix_detalle_producto (producto_id),
    CONSTRAINT fk_detalle_pedido FOREIGN KEY (pedido_id) REFERENCES pedidos (id),
    CONSTRAINT fk_detalle_producto FOREIGN KEY (producto_id) REFERENCES productos (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE inventario_movimientos (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    producto_id INT UNSIGNED NOT NULL,
    delta INT NOT NULL,
    motivo VARCHAR(80) NOT NULL,
    creado_en DATETIME NOT NULL,
    PRIMARY KEY (id),
    KEY ix_inventario_producto (producto_id),
    CONSTRAINT fk_inventario_producto FOREIGN KEY (producto_id) REFERENCES productos (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE auditoria_demo (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    entidad VARCHAR(40) NOT NULL,
    accion VARCHAR(40) NOT NULL,
    detalle VARCHAR(255) NOT NULL,
    creado_en DATETIME NOT NULL DEFAULT '2026-01-01 00:00:00',
    PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT INTO clientes (id, nombre, email, ciudad, activo, creado_en) VALUES
    (1, 'María López', 'maria@example.invalid', 'Córdoba', 1, '2026-01-02 09:00:00'),
    (2, 'Luis Pérez', 'luis@example.invalid', 'Sevilla', 1, '2026-01-02 09:10:00'),
    (3, 'Marta Núñez', NULL, 'Málaga', 1, '2026-01-02 09:20:00');

INSERT INTO productos (id, sku, nombre, precio, activo) VALUES
    (1, 'TEC-001', 'Teclado compacto', 25.50, 1),
    (2, 'RAT-001', 'Ratón inalámbrico', 15.00, 1),
    (3, 'MON-001', 'Monitor LED', 120.00, 1);

INSERT INTO pedidos (id, cliente_id, estado, total, fecha, creado_en) VALUES
    (1, 1, 'PAGADO', 0.00, '2026-01-05', '2026-01-05 10:00:00'),
    (2, 2, 'PENDIENTE', 0.00, '2026-01-06', '2026-01-06 11:00:00'),
    (3, 1, 'ENVIADO', 0.00, '2026-01-07', '2026-01-07 12:00:00');

DELIMITER $$
CREATE TRIGGER trg_detalle_pedido_after_insert
AFTER INSERT ON detalle_pedido
FOR EACH ROW
BEGIN
    UPDATE pedidos
       SET total = total + (NEW.cantidad * NEW.precio_unitario)
     WHERE id = NEW.pedido_id;
    INSERT INTO auditoria_demo (entidad, accion, detalle, creado_en)
    VALUES ('detalle_pedido', 'INSERT',
            CONCAT('pedido=', NEW.pedido_id, ';producto=', NEW.producto_id),
            '2026-01-10 10:00:00');
END$$
DELIMITER ;

INSERT INTO detalle_pedido (pedido_id, producto_id, cantidad, precio_unitario) VALUES
    (1, 1, 2, 25.50),
    (1, 2, 1, 15.00),
    (2, 3, 1, 120.00),
    (3, 2, 3, 15.00),
    (3, 1, 1, 25.50);

INSERT INTO inventario_movimientos (producto_id, delta, motivo, creado_en) VALUES
    (1, 10, 'entrada inicial', '2026-01-03 08:00:00'),
    (2, 12, 'entrada inicial', '2026-01-03 08:05:00'),
    (3, 4, 'entrada inicial', '2026-01-03 08:10:00'),
    (2, -3, 'salida pedido', '2026-01-07 12:30:00');

CREATE VIEW vista_resumen_pedidos AS
SELECT p.id AS pedido_id,
       c.nombre AS cliente,
       p.estado,
       p.fecha,
       p.total
  FROM pedidos p
  JOIN clientes c ON c.id = p.cliente_id;

DELIMITER $$
CREATE PROCEDURE sp_total_cliente(
    IN p_cliente BIGINT UNSIGNED,
    OUT p_total DECIMAL(12,2)
)
BEGIN
    SELECT COALESCE(SUM(total), 0.00)
      INTO p_total
      FROM pedidos
     WHERE cliente_id = p_cliente;
END$$

CREATE FUNCTION fn_descuento_cliente(p_cliente BIGINT UNSIGNED)
RETURNS DECIMAL(12,2)
DETERMINISTIC
READS SQL DATA
RETURN ROUND((
    SELECT COALESCE(SUM(total), 0.00)
      FROM pedidos
     WHERE cliente_id = p_cliente
) * 0.10, 2)$$

CREATE EVENT ev_limpieza_auditoria
ON SCHEDULE EVERY 1 DAY
STARTS '2030-01-01 00:00:00'
DISABLE
DO DELETE FROM auditoria_demo
    WHERE creado_en < (UTC_TIMESTAMP() - INTERVAL 365 DAY)$$
DELIMITER ;

-- Dump completed on 2026-01-10 10:00:00
