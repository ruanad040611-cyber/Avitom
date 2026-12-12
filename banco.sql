CREATE DATABASE IF NOT EXISTS `Avitom`
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE `Avitom`;

CREATE TABLE IF NOT EXISTS usuarios (
    id INT NOT NULL AUTO_INCREMENT,
    nome VARCHAR(100) NOT NULL,
    senha VARCHAR(255) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_usuarios_nome (nome)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS posts (
    id_posts INT NOT NULL AUTO_INCREMENT,
    usuario_id INT NOT NULL,
    nome_arquivo VARCHAR(255) NOT NULL,
    curtidas INT NOT NULL DEFAULT 0,
    comentarios TEXT NULL,
    PRIMARY KEY (id_posts),
    KEY idx_posts_usuario_id (usuario_id),
    CONSTRAINT fk_posts_usuario
        FOREIGN KEY (usuario_id) REFERENCES usuarios (id)
        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS relacionamentos (
    seguidor_id INT NOT NULL,
    seguido_id INT NOT NULL,
    PRIMARY KEY (seguidor_id, seguido_id),
    KEY idx_relacionamentos_seguido_id (seguido_id),
    CONSTRAINT fk_relacionamentos_seguidor
        FOREIGN KEY (seguidor_id) REFERENCES usuarios (id)
        ON DELETE CASCADE,
    CONSTRAINT fk_relacionamentos_seguido
        FOREIGN KEY (seguido_id) REFERENCES usuarios (id)
        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS fotos_perfil (
    usuario_id INT NOT NULL,
    nome_arquivo VARCHAR(255) NOT NULL,
    PRIMARY KEY (usuario_id),
    CONSTRAINT fk_fotos_perfil_usuario
        FOREIGN KEY (usuario_id) REFERENCES usuarios (id)
        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS curtidas_posts (
    usuario_id INT NOT NULL,
    post_id INT NOT NULL,
    PRIMARY KEY (usuario_id, post_id),
    KEY idx_curtidas_posts_post_id (post_id),
    CONSTRAINT fk_curtidas_posts_usuario
        FOREIGN KEY (usuario_id) REFERENCES usuarios (id)
        ON DELETE CASCADE,
    CONSTRAINT fk_curtidas_posts_post
        FOREIGN KEY (post_id) REFERENCES posts (id_posts)
        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
