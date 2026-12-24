-- EventSphere calendar upgrade for the existing five-table database.
-- Select the correct database in the TiDB SQL Editor before running.
-- Verify your backup and pause event writes during the upgrade.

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

-- Add metadata only for recognized fictional events. Preserve existing metadata.
INSERT INTO event_schedule (event_id,demo_key)
SELECT candidates.event_id, candidates.marker FROM (
    SELECT e.event_id, CASE
        WHEN e.title='Robotics Lab Open House' AND e.location='Engineering Block, Lab 3'
          AND e.description='Build a line-following robot in pairs. Kits and tools are provided.'
          AND e.event_time='10:00:00' AND e.max_participants=32 THEN 'seed-0'
        WHEN e.title='Campus Photo Walk' AND e.location='Library Steps'
          AND e.description='Explore the gardens at golden hour and share your favourite shot. Bring a phone or camera.'
          AND e.event_time='16:30:00' AND e.max_participants=25 THEN 'seed-1'
        WHEN e.title='Interdepartmental Quiz' AND e.location='Seminar Hall B'
          AND e.description='Test your knowledge of music, sport and science. Join solo and form teams on arrival.'
          AND e.event_time='14:00:00' AND e.max_participants=60 THEN 'seed-2'
        WHEN e.title='Open Mic Evening' AND e.location='Open Air Theatre'
          AND e.description='Perform a poem, a song or five minutes of comedy, or come along to cheer on your friends.'
          AND e.event_time='17:30:00' AND e.max_participants=120 THEN 'seed-3'
        WHEN e.title='Badminton Doubles Mixer' AND e.location='Indoor Sports Centre'
          AND e.description='Meet a new partner and play a round of friendly doubles. All skill levels welcome.'
          AND e.event_time='08:00:00' AND e.max_participants=40 THEN 'seed-4'
        WHEN e.title='Mock Interview Workshop' AND e.location='Placement Centre'
          AND e.description='Practise an interview with a recent graduate and get feedback. Bring a copy of your CV.'
          AND e.event_time='11:00:00' AND e.max_participants=48 THEN 'seed-5'
        WHEN e.title='24-Hour Campus Hackathon' AND e.location='Innovation Lab'
          AND RIGHT(e.description, CHAR_LENGTH('Coding Club · 72 seats already reserved. The remaining seats are open for online registration.'))='Coding Club · 72 seats already reserved. The remaining seats are open for online registration.' THEN 'campus-hackathon'
        WHEN e.title='Annual Theatre Fest Auditions' AND e.location='Black Box Theatre'
          AND RIGHT(e.description, CHAR_LENGTH('Dramatics Society · 21 seats already reserved. The remaining seats are open for online registration.'))='Dramatics Society · 21 seats already reserved. The remaining seats are open for online registration.' THEN 'theatre-auditions'
        WHEN e.title='Block Printing Workshop' AND e.location='Fine Arts Studio'
          AND RIGHT(e.description, CHAR_LENGTH('Fine Arts Club · 17 seats already reserved. The remaining seats are open for online registration.'))='Fine Arts Club · 17 seats already reserved. The remaining seats are open for online registration.' THEN 'printmaking'
        WHEN e.title='Interdepartmental Quiz Finals' AND e.location='Seminar Hall B'
          AND RIGHT(e.description, CHAR_LENGTH('Quiz Society · 24 seats already reserved. The remaining seats are open for online registration.'))='Quiz Society · 24 seats already reserved. The remaining seats are open for online registration.' THEN 'quiz-finals'
        WHEN e.title='Lakeside Bird Walk' AND e.location='North Gate'
          AND RIGHT(e.description, CHAR_LENGTH('Nature Club · 19 seats already reserved. The remaining seats are open for online registration.'))='Nature Club · 19 seats already reserved. The remaining seats are open for online registration.' THEN 'lake-walk'
        ELSE NULL END AS marker
    FROM events AS e
    LEFT JOIN event_schedule AS s ON s.event_id=e.event_id
    WHERE s.event_id IS NULL
) AS candidates
WHERE candidates.marker IS NOT NULL;

SELECT DATABASE() AS selected_database,
       (SELECT COUNT(*) FROM information_schema.tables
        WHERE table_schema=DATABASE() AND table_name IN
        ('users','student_profiles','organizer_profiles','events','participants','event_schedule','schedule_days','notifications')) AS expected_tables_present,
       (SELECT COUNT(*) FROM users) AS accounts,
       (SELECT COUNT(*) FROM events) AS events_kept,
       (SELECT COUNT(*) FROM participants) AS registrations,
       (SELECT COUNT(*) FROM event_schedule WHERE demo_key IS NOT NULL) AS fictional_events;
