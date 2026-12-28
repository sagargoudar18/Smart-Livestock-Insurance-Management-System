CREATE DATABASE IF NOT EXISTS livestock_insurance CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE livestock_insurance;

CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NOT NULL,
  mobile VARCHAR(20) NOT NULL UNIQUE,
  email VARCHAR(120) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  role VARCHAR(20) NOT NULL,
  profile_picture VARCHAR(255),
  active BOOLEAN DEFAULT TRUE,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS farmers (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL UNIQUE,
  aadhaar_masked VARCHAR(14),
  address VARCHAR(255) NOT NULL,
  village VARCHAR(100) NOT NULL,
  taluk VARCHAR(100) NOT NULL,
  district VARCHAR(100) NOT NULL,
  state VARCHAR(100) NOT NULL,
  latitude DOUBLE,
  longitude DOUBLE,
  category VARCHAR(50),
  FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS veterinary_doctors (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL UNIQUE,
  registration_number VARCHAR(100) NOT NULL UNIQUE,
  qualification VARCHAR(150),
  working_location VARCHAR(150),
  assigned_district VARCHAR(100),
  FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS insurance_policies (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(150) NOT NULL,
  provider VARCHAR(150) NOT NULL,
  coverage_amount DECIMAL(12,2) NOT NULL,
  premium_amount DECIMAL(12,2) NOT NULL,
  description TEXT,
  active BOOLEAN DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS animals (
  id INT AUTO_INCREMENT PRIMARY KEY,
  animal_id VARCHAR(30) NOT NULL UNIQUE,
  farmer_id INT NOT NULL,
  animal_type VARCHAR(30) NOT NULL,
  breed VARCHAR(100),
  age VARCHAR(30),
  gender VARCHAR(20),
  colour VARCHAR(50),
  identification_marks VARCHAR(255),
  purchase_date DATE,
  health_information TEXT,
  photograph VARCHAR(255),
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (farmer_id) REFERENCES farmers(id)
);

CREATE TABLE IF NOT EXISTS animal_insurance (
  id INT AUTO_INCREMENT PRIMARY KEY,
  policy_number VARCHAR(40) NOT NULL UNIQUE,
  animal_id INT NOT NULL,
  policy_id INT NOT NULL,
  farmer_id INT NOT NULL,
  payable_premium DECIMAL(12,2) NOT NULL,
  subsidy_amount DECIMAL(12,2) DEFAULT 0,
  status VARCHAR(30) DEFAULT 'Pending',
  rejection_reason TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (animal_id) REFERENCES animals(id),
  FOREIGN KEY (policy_id) REFERENCES insurance_policies(id),
  FOREIGN KEY (farmer_id) REFERENCES farmers(id)
);

CREATE TABLE IF NOT EXISTS insurance_claims (
  id INT AUTO_INCREMENT PRIMARY KEY,
  claim_id VARCHAR(40) NOT NULL UNIQUE,
  insurance_id INT NOT NULL,
  farmer_id INT NOT NULL,
  incident_date DATE NOT NULL,
  claim_type VARCHAR(50) NOT NULL,
  description TEXT NOT NULL,
  animal_condition VARCHAR(100),
  location VARCHAR(255),
  latitude DOUBLE,
  longitude DOUBLE,
  status VARCHAR(40) DEFAULT 'Claim Submitted',
  approved_amount DECIMAL(12,2),
  rejection_reason TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (insurance_id) REFERENCES animal_insurance(id),
  FOREIGN KEY (farmer_id) REFERENCES farmers(id)
);

CREATE TABLE IF NOT EXISTS doctor_assignments (
  id INT AUTO_INCREMENT PRIMARY KEY,
  claim_id INT NOT NULL,
  doctor_id INT NOT NULL,
  status VARCHAR(40) DEFAULT 'Assigned',
  assigned_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (claim_id) REFERENCES insurance_claims(id),
  FOREIGN KEY (doctor_id) REFERENCES veterinary_doctors(id)
);

CREATE TABLE IF NOT EXISTS veterinary_reports (
  id INT AUTO_INCREMENT PRIMARY KEY,
  claim_id INT NOT NULL,
  doctor_id INT NOT NULL,
  inspection_date DATETIME,
  latitude DOUBLE,
  longitude DOUBLE,
  animal_verified BOOLEAN DEFAULT FALSE,
  identification_verified BOOLEAN DEFAULT FALSE,
  health_findings TEXT,
  remarks TEXT,
  death_observations TEXT,
  status VARCHAR(20) DEFAULT 'Draft',
  submitted_at DATETIME,
  FOREIGN KEY (claim_id) REFERENCES insurance_claims(id),
  FOREIGN KEY (doctor_id) REFERENCES veterinary_doctors(id)
);

CREATE TABLE IF NOT EXISTS government_schemes (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(200) NOT NULL,
  department VARCHAR(200) NOT NULL,
  category VARCHAR(100) NOT NULL,
  description TEXT,
  objectives TEXT,
  eligibility TEXT,
  benefits TEXT,
  documents TEXT,
  application_process TEXT,
  official_link VARCHAR(500),
  availability VARCHAR(100),
  active BOOLEAN DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS scheme_applications (
  id INT AUTO_INCREMENT PRIMARY KEY,
  farmer_id INT NOT NULL,
  scheme_id INT NOT NULL,
  status VARCHAR(40) DEFAULT 'Pending verification',
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (farmer_id) REFERENCES farmers(id),
  FOREIGN KEY (scheme_id) REFERENCES government_schemes(id)
);

CREATE TABLE IF NOT EXISTS notifications (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  message VARCHAR(500) NOT NULL,
  `read` BOOLEAN DEFAULT FALSE,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS payments (
  id INT AUTO_INCREMENT PRIMARY KEY,
  claim_id INT NOT NULL,
  amount DECIMAL(12,2) NOT NULL,
  status VARCHAR(30) DEFAULT 'Pending',
  transaction_reference VARCHAR(100),
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (claim_id) REFERENCES insurance_claims(id)
);

CREATE TABLE IF NOT EXISTS claim_evidence (
  id INT AUTO_INCREMENT PRIMARY KEY,
  claim_id INT NOT NULL,
  filename VARCHAR(255) NOT NULL,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (claim_id) REFERENCES insurance_claims(id)
);

CREATE TABLE IF NOT EXISTS inspection_evidence (
  id INT AUTO_INCREMENT PRIMARY KEY,
  report_id INT NOT NULL,
  filename VARCHAR(255) NOT NULL,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (report_id) REFERENCES veterinary_reports(id)
);

CREATE TABLE IF NOT EXISTS support_tickets (
  id INT AUTO_INCREMENT PRIMARY KEY,
  ticket_id VARCHAR(40) NOT NULL UNIQUE,
  farmer_id INT NOT NULL,
  category VARCHAR(80) NOT NULL,
  description TEXT NOT NULL,
  contact_phone VARCHAR(20) NOT NULL,
  attachment VARCHAR(255),
  status VARCHAR(20) DEFAULT 'Open',
  admin_response TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (farmer_id) REFERENCES farmers(id)
);
