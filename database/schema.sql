CREATE TABLE IF NOT EXISTS users (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    email VARCHAR(254) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('admin','organizer','student') NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    session_version INT NOT NULL DEFAULT 1,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (active IN (0,1)),
    CHECK (role <> ''),
    INDEX role_name (role, name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS organizer_profiles (
    user_id INT PRIMARY KEY,
    department VARCHAR(100) NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS student_profiles (
    user_id INT PRIMARY KEY,
    stream VARCHAR(100),
    academic_year TINYINT UNSIGNED,
    roll_number VARCHAR(40),
    phone VARCHAR(16),
    photo MEDIUMBLOB,
    CHECK (academic_year BETWEEN 1 AND 8),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS events (
    event_id INT AUTO_INCREMENT PRIMARY KEY,
    title VARCHAR(150) NOT NULL,
    description TEXT NOT NULL,
    event_date DATE NOT NULL,
    event_time TIME,
    location VARCHAR(150) NOT NULL,
    max_participants INT,
    status ENUM('upcoming','ongoing','completed','cancelled','archived') NOT NULL,
    created_by INT NOT NULL,
    organizer_id INT,
    CHECK (status <> ''),
    CHECK (status='archived' OR (event_time IS NOT NULL AND max_participants IS NOT NULL)),
    CHECK (event_time BETWEEN '00:00:00' AND '23:59:59'),
    CHECK (max_participants > 0),
    FOREIGN KEY (created_by) REFERENCES users(user_id) ON DELETE RESTRICT,
    FOREIGN KEY (organizer_id) REFERENCES users(user_id) ON DELETE RESTRICT,
    INDEX status_date (status, event_date, event_time),
    INDEX organizer_date (organizer_id, event_date, event_time),
    INDEX calendar (event_date, event_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS participants (
    participant_id INT AUTO_INCREMENT PRIMARY KEY,
    event_id INT NOT NULL,
    student_id INT NOT NULL,
    registered_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    attendance BOOLEAN DEFAULT NULL,
    CHECK (attendance IN (0,1)),
    UNIQUE KEY event_student (event_id,student_id),
    INDEX student_events (student_id,event_id),
    FOREIGN KEY (event_id) REFERENCES events(event_id) ON DELETE CASCADE,
    FOREIGN KEY (student_id) REFERENCES users(user_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS event_schedule (
    event_id INT PRIMARY KEY,
    end_time TIME,
    demo_key VARCHAR(60),
    CHECK (end_time BETWEEN '00:00:00' AND '23:59:59'),
    INDEX demo_lookup (demo_key),
    FOREIGN KEY (event_id) REFERENCES events(event_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS schedule_days (
    schedule_date DATE PRIMARY KEY
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS notifications (
    notification_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    event_id INT,
    audience ENUM('admin','organizer','student') NOT NULL,
    kind VARCHAR(24) NOT NULL,
    dedupe_key VARCHAR(128) NOT NULL,
    title VARCHAR(100) NOT NULL,
    message VARCHAR(500) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    read_at DATETIME,
    UNIQUE KEY once_per_user (user_id,dedupe_key),
    INDEX inbox (user_id,read_at,notification_id),
    INDEX event_notices (event_id,kind),
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
    FOREIGN KEY (event_id) REFERENCES events(event_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
