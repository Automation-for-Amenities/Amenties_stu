CREATE TABLE IF NOT EXISTS students (
    student_id SERIAL PRIMARY KEY,
    student_name VARCHAR(150) NOT NULL,
    roll_number VARCHAR(50) NOT NULL,
    department VARCHAR(100) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS documents (
    document_id SERIAL PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    file_name VARCHAR(255) NOT NULL,
    file_path TEXT NOT NULL,
    file_type VARCHAR(20),
    file_size BIGINT,
    page_count INTEGER DEFAULT 1,
    document_status VARCHAR(50) DEFAULT 'Uploaded',
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS print_orders (
    order_id SERIAL PRIMARY KEY,
    order_code VARCHAR(50) UNIQUE,
    tracking_id VARCHAR(50) UNIQUE NOT NULL,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    document_id INTEGER NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    print_type VARCHAR(50) NOT NULL,
    copies INTEGER NOT NULL DEFAULT 1,
    selected_pages JSONB,
    pages INTEGER NOT NULL DEFAULT 1,
    print_sides VARCHAR(30) DEFAULT 'Single-sided',
    orientation VARCHAR(20) DEFAULT 'Portrait',
    paper_size VARCHAR(20) NOT NULL DEFAULT 'A4',
    pages_per_sheet INTEGER NOT NULL DEFAULT 1,
    margins VARCHAR(30) NOT NULL DEFAULT 'Default',
    scale VARCHAR(30) NOT NULL DEFAULT 'Default',
    scale_percent INTEGER NOT NULL DEFAULT 100,
    headers_footers BOOLEAN NOT NULL DEFAULT TRUE,
    background_graphics BOOLEAN NOT NULL DEFAULT FALSE,
    notes TEXT DEFAULT '',
    status VARCHAR(50) NOT NULL DEFAULT 'Order Placed',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Dedicated print settings table keyed by tracking_id (UNIQUE) and referencing order_id
CREATE TABLE IF NOT EXISTS print_settings (
    setting_id SERIAL PRIMARY KEY,
    tracking_id VARCHAR(50) UNIQUE NOT NULL REFERENCES print_orders(tracking_id) ON DELETE CASCADE,
    order_id INTEGER UNIQUE NOT NULL REFERENCES print_orders(order_id) ON DELETE CASCADE,
    print_type VARCHAR(50) NOT NULL,
    copies INTEGER NOT NULL DEFAULT 1,
    pages INTEGER NOT NULL DEFAULT 1,
    selected_pages JSONB,
    print_sides VARCHAR(30) NOT NULL DEFAULT 'Single-sided',
    orientation VARCHAR(20) NOT NULL DEFAULT 'Portrait',
    paper_size VARCHAR(20) NOT NULL DEFAULT 'A4',
    pages_per_sheet INTEGER NOT NULL DEFAULT 1,
    margins VARCHAR(30) NOT NULL DEFAULT 'Default',
    scale VARCHAR(30) NOT NULL DEFAULT 'Default',
    scale_percent INTEGER NOT NULL DEFAULT 100,
    headers_footers BOOLEAN NOT NULL DEFAULT TRUE,
    background_graphics BOOLEAN NOT NULL DEFAULT FALSE,
    notes TEXT DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS cost_estimates (
    estimate_id SERIAL PRIMARY KEY,
    order_id INTEGER UNIQUE NOT NULL REFERENCES print_orders(order_id) ON DELETE CASCADE,
    cost_per_page NUMERIC(10, 2) NOT NULL,
    total_pages INTEGER NOT NULL,
    copies INTEGER NOT NULL,
    total_cost NUMERIC(10, 2) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS qr_passes (
    pass_id SERIAL PRIMARY KEY,
    order_id INTEGER UNIQUE NOT NULL REFERENCES print_orders(order_id) ON DELETE CASCADE,
    pass_token VARCHAR(64) UNIQUE NOT NULL,
    qr_payload TEXT NOT NULL,
    qr_image_path TEXT,
    pass_status VARCHAR(20) NOT NULL DEFAULT 'Active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS recent_activities (
    activity_id SERIAL PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    order_id INTEGER REFERENCES print_orders(order_id) ON DELETE SET NULL,
    activity_title VARCHAR(150) NOT NULL,
    activity_description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS feedback (
    feedback_id SERIAL PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    category VARCHAR(100) NOT NULL,
    rating INTEGER NOT NULL,
    message TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS campus_files (
    campus_file_id SERIAL PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    file_name VARCHAR(255) NOT NULL,
    file_path TEXT NOT NULL,
    title VARCHAR(255),
    subject VARCHAR(100),
    description TEXT,
    file_size BIGINT,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS temporary_vault (
    vault_id SERIAL PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES students(student_id) ON DELETE CASCADE,
    file_name VARCHAR(255) NOT NULL,
    file_path TEXT NOT NULL,
    file_size BIGINT,
    saved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_print_orders_student_id ON print_orders(student_id);
CREATE INDEX IF NOT EXISTS idx_print_orders_tracking_id ON print_orders(tracking_id);
CREATE INDEX IF NOT EXISTS idx_print_settings_tracking_id ON print_settings(tracking_id);
CREATE INDEX IF NOT EXISTS idx_temporary_vault_student_id ON temporary_vault(student_id);

-- Additive printing enhancements (safe for existing student/order records).
ALTER TABLE print_orders ADD COLUMN IF NOT EXISTS print_quality VARCHAR(20) NOT NULL DEFAULT 'Standard';
ALTER TABLE print_orders ADD COLUMN IF NOT EXISTS collate_copies BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE print_orders ADD COLUMN IF NOT EXISTS stapling VARCHAR(30) NOT NULL DEFAULT 'None';
ALTER TABLE print_orders ADD COLUMN IF NOT EXISTS binding VARCHAR(30) NOT NULL DEFAULT 'None';
ALTER TABLE print_settings ADD COLUMN IF NOT EXISTS print_quality VARCHAR(20) NOT NULL DEFAULT 'Standard';
ALTER TABLE print_settings ADD COLUMN IF NOT EXISTS collate_copies BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE print_settings ADD COLUMN IF NOT EXISTS stapling VARCHAR(30) NOT NULL DEFAULT 'None';
ALTER TABLE print_settings ADD COLUMN IF NOT EXISTS binding VARCHAR(30) NOT NULL DEFAULT 'None';
