use chrono::NaiveDate;
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct ItineraryLeg {
    pub id: String,
    pub country_code: String,
    pub country_name: String,
    pub entry_date: NaiveDate,
    pub exit_date: NaiveDate,
    #[serde(default = "default_transport")]
    pub transport_type: String,
    #[serde(default)]
    pub is_schengen: bool,
    pub stay_limit_days: Option<i64>,
    pub estimated_cost: Option<f64>,
}

fn default_transport() -> String {
    "air".to_string()
}

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct UserProfileInput {
    #[serde(default)]
    pub citizenships: Vec<String>,
    #[serde(default)]
    pub residencies: Vec<String>,
    pub passport_expiry: Option<NaiveDate>,
    #[serde(default = "default_alert_months")]
    pub passport_alert_threshold_months: i64,
}

fn default_alert_months() -> i64 {
    9
}

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct VisaInput {
    pub id: String,
    pub country_code: String,
    pub visa_type: String,
    pub expiry_date: NaiveDate,
}

#[derive(Debug, Clone, Deserialize)]
pub struct EvaluateComplianceRequest {
    pub itinerary: Vec<ItineraryLeg>,
    pub profile: Option<UserProfileInput>,
    #[serde(default)]
    pub visas: Vec<VisaInput>,
    #[serde(default = "default_buffer")]
    pub schengen_safety_buffer_days: i64,
}

fn default_buffer() -> i64 {
    2
}

#[derive(Debug, Clone, Serialize)]
pub struct SchengenReport {
    pub is_compliant: bool,
    pub overstay_days: i64,
    pub max_days_in_window: i64,
    pub effective_limit_days: i64,
    pub buffer_days: i64,
    pub critical_date: Option<NaiveDate>,
    pub window_start: Option<NaiveDate>,
    pub notes: Vec<String>,
    pub suggested_pivots: Vec<String>,
}

#[derive(Debug, Clone, Serialize)]
pub struct CountryStayAlert {
    pub country_code: String,
    pub country_name: String,
    pub leg_id: String,
    pub stay_days: i64,
    pub limit_days: i64,
    pub overstay_days: i64,
    pub message: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct TaxResidencyAlert {
    pub country_code: String,
    pub country_name: String,
    pub year: i32,
    pub days_in_year: i64,
    pub threshold_days: i64,
    pub severity: String, // "warning" | "critical"
    pub message: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct DocumentIssue {
    pub id: String,
    #[serde(rename = "type")]
    pub issue_type: String, // "passport" | "visa"
    pub severity: String,   // "critical" | "warning"
    pub message: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct PassportStatus {
    pub is_critical: bool,
    pub is_warning: bool,
    pub months_remaining: i64,
}

#[derive(Debug, Clone, Serialize)]
pub struct TimelinePoint {
    pub date: String,
    pub iso_date: NaiveDate,
    pub days_spent: i64,
    pub limit: i64,
}

#[derive(Debug, Clone, Serialize)]
pub struct FullComplianceReport {
    pub is_compliant: bool,
    pub overall_score: u8,
    pub overstay_days: i64,
    pub critical_date: Option<NaiveDate>,
    pub schengen: SchengenReport,
    pub country_stay_alerts: Vec<CountryStayAlert>,
    pub tax_residency_alerts: Vec<TaxResidencyAlert>,
    pub document_issues: Vec<DocumentIssue>,
    pub passport_status: PassportStatus,
    pub timeline: Vec<TimelinePoint>,
    pub total_estimated_visa_cost: f64,
    pub notes: Vec<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct VisaResolveRequest {
    pub citizenships: Vec<String>,
    pub destination: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct VisaRequirementResponse {
    pub best_citizenship: String,
    pub destination: String,
    #[serde(rename = "type")]
    pub requirement_type: String,
    pub stay_limit_days: i64,
    pub notes: String,
    pub estimated_cost: f64,
    pub portal_url: Option<String>,
    pub is_schengen: bool,
}
