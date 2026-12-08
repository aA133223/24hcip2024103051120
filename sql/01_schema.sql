-- 项目一：Redis 聊天室 —— MySQL 8.0 权威持久层建库建表脚本
-- 直接执行：mysql -h127.0.0.1 -P3308 -uroot < sql/01_schema.sql

CREATE DATABASE IF NOT EXISTS chatroom
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;

USE chatroom;

-- 账号表：昵称唯一约束是昵称唯一性的最终裁决
CREATE TABLE IF NOT EXISTS account (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  nickname      VARCHAR(32)     NOT NULL,
  status        TINYINT         NOT NULL DEFAULT 1 COMMENT '1=正常 0=停用',
  created_at    DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  last_login_at DATETIME(3)     NULL     DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_nickname (nickname)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='账号表：昵称唯一性的最终裁决';

-- 消息表：历史事实，只由归档 Worker 幂等写入
CREATE TABLE IF NOT EXISTS message (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '消息序号',
  idem_key    CHAR(32)        NOT NULL COMMENT '幂等键，与 Redis 消息体共用同一值',
  nickname    VARCHAR(32)     NOT NULL COMMENT '冗余昵称，读历史不做跨库 JOIN',
  content     VARCHAR(500)    NOT NULL,
  sent_at     DATETIME(3)     NOT NULL,
  archived_at DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_idem (idem_key),
  KEY idx_sent_at (sent_at),
  KEY idx_nick_seq (nickname, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='消息表：历史消息冷区';

-- 审计表：登录与登出留痕
CREATE TABLE IF NOT EXISTS audit_log (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  nickname   VARCHAR(32)     NOT NULL,
  action     ENUM('login','logout') NOT NULL,
  ip         VARCHAR(45)     NOT NULL DEFAULT '',
  created_at DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  KEY idx_nick_time (nickname, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='审计表：登录与登出动作';
