use std::collections::{BTreeMap, HashMap};

use chrono::{Datelike, Duration, NaiveDate, Utc};

use crate::models::{
    CountryStayAlert, DocumentIssue, EvaluateComplianceRequest, FullComplianceReport,
    ItineraryLeg, PassportStatus, SchengenReport, TaxResidencyAlert, TimelinePoint,
    UserProfileInput, VisaInput,
};
use crate::visa_matrix::is_schengen_code;

pub fn evaluate_compliance(req: &EvaluateComplianceRequest) -> FullComplianceReport {
    let mut legs: Vec<ItineraryLeg> = req
        .itinerary
        .iter()
        .cloned()
        .map(|mut leg| {
            if !leg.is_schengen && is_schengen_code(&leg.country_code) {
                leg.is_schengen = true;
            }
            leg
        })
        .collect();

    legs.sort_by_key(|l| l.entry_date);

    let buffer = req.schengen_safety_buffer_days.clamp(0, 15);
    let (schengen, timeline) = evaluate_schengen(&legs, buffer);
    let country_stay_alerts = evaluate_country_stays(&legs);
    let tax_residency_alerts = evaluate_tax_residency(&legs);
    let passport_status = evaluate_passport_status(req.profile.as_ref());
    let document_issues = evaluate_documents(&legs, req.profile.as_ref(), &req.visas);

    let total_estimated_visa_cost: f64 = legs
        .iter()
        .map(|l| l.estimated_cost.unwrap_or(0.0))
        .sum();

    let mut notes = schengen.notes.clone();
    for alert in &country_stay_alerts {
        notes.push(alert.message.clone());
    }
    for alert in &tax_residency_alerts {
        notes.push(alert.message.clone());
    }
    for issue in &document_issues {
        if issue.severity == "critical" {
            notes.push(issue.message.clone());
        }
    }

    let has_critical_doc = document_issues.iter().any(|i| i.severity == "critical");
    let has_critical_tax = tax_residency_alerts.iter().any(|t| t.severity == "critical");
    let is_compliant = schengen.is_compliant && country_stay_alerts.is_empty() && !has_critical_doc;

    let total_overstay = schengen.overstay_days
        + country_stay_alerts.iter().map(|a| a.overstay_days).sum::<i64>();

    // Compute 0-100 legality score
    let mut score: i32 = 100;
    if !schengen.is_compliant {
        score -= (25 + (schengen.overstay_days as i32 * 2)).min(50);
    }
    score -= (country_stay_alerts.len() as i32 * 15).min(30);
    if has_critical_doc {
        score -= 25;
    } else if !document_issues.is_empty() {
        score -= 10;
    }
    if has_critical_tax {
        score -= 15;
    }
    let overall_score = score.clamp(0, 100) as u8;

    FullComplianceReport {
        is_compliant,
        overall_score,
        overstay_days: total_overstay,
        critical_date: schengen.critical_date,
        schengen,
        country_stay_alerts,
        tax_residency_alerts,
        document_issues,
        passport_status,
        timeline,
        total_estimated_visa_cost,
        notes,
    }
}

fn evaluate_schengen(legs: &[ItineraryLeg], buffer_days: i64) -> (SchengenReport, Vec<TimelinePoint>) {
    let effective_limit = 90 - buffer_days;
    let schengen_legs: Vec<&ItineraryLeg> = legs.iter().filter(|l| l.is_schengen).collect();

    if legs.is_empty() || schengen_legs.is_empty() {
        return (
            SchengenReport {
                is_compliant: true,
                overstay_days: 0,
                max_days_in_window: 0,
                effective_limit_days: effective_limit,
                buffer_days,
                critical_date: None,
                window_start: None,
                notes: vec!["No Schengen travel detected.".to_string()],
                suggested_pivots: vec![],
            },
            vec![],
        );
    }

    let start_date = legs.iter().map(|l| l.entry_date).min().unwrap();
    let end_date = legs.iter().map(|l| l.exit_date).max().unwrap();

    let mut max_days_in_window: i64 = 0;
    let mut max_overstay: i64 = 0;
    let mut critical_date: Option<NaiveDate> = None;
    let mut first_breach_date: Option<NaiveDate> = None;
    let mut raw_timeline: Vec<TimelinePoint> = Vec::new();

    let mut d = start_date;
    while d <= end_date {
        let window_start = d - Duration::days(179);
        let mut days_in_schengen: i64 = 0;

        for leg in &schengen_legs {
            let overlap_start = leg.entry_date.max(window_start);
            let overlap_end = leg.exit_date.min(d);
            if overlap_start <= overlap_end {
                days_in_schengen += (overlap_end - overlap_start).num_days() + 1;
            }
        }

        if days_in_schengen > max_days_in_window {
            max_days_in_window = days_in_schengen;
        }

        if days_in_schengen > effective_limit {
            if first_breach_date.is_none() {
                first_breach_date = Some(d);
            }
            let overstay = days_in_schengen - effective_limit;
            if overstay > max_overstay {
                max_overstay = overstay;
                critical_date = Some(d);
            }
        }

        raw_timeline.push(TimelinePoint {
            date: d.format("%b %d").to_string(),
            iso_date: d,
            days_spent: days_in_schengen,
            limit: effective_limit,
        });

        d += Duration::days(1);
    }

    // Downsample timeline if > 60 points for chart readability
    let timeline = if raw_timeline.len() > 60 {
        let step = (raw_timeline.len() / 40).max(1);
        raw_timeline
            .into_iter()
            .enumerate()
            .filter(|(i, _)| i % step == 0)
            .map(|(_, pt)| pt)
            .collect()
    } else {
        raw_timeline
    };

    let mut notes = Vec::new();
    let suggested_pivots = if max_overstay > 0 {
        if let Some(first) = first_breach_date {
            notes.push(format!(
                "Schengen limit ({}-day safety limit, {}-day buffer) exceeded starting {}. Peak: {} days in 180-day window.",
                effective_limit, buffer_days, first, max_days_in_window
            ));
        }
        if let Some(crit) = critical_date {
            let ws = crit - Duration::days(179);
            notes.push(format!(
                "Critical peak overstay of {} days on {} (180-day window {} to {}).",
                max_overstay, crit, ws, crit
            ));
        }
        vec![
            "United Kingdom".into(),
            "Ireland".into(),
            "Albania".into(),
            "Montenegro".into(),
            "Cyprus".into(),
            "Turkey".into(),
            "Georgia".into(),
        ]
    } else {
        notes.push(format!(
            "Schengen compliance verified: peak {} / {} days used ({}-day safety buffer applied).",
            max_days_in_window, effective_limit, buffer_days
        ));
        vec![]
    };

    let report = SchengenReport {
        is_compliant: max_overstay == 0,
        overstay_days: max_overstay,
        max_days_in_window,
        effective_limit_days: effective_limit,
        buffer_days,
        critical_date,
        window_start: critical_date.map(|c| c - Duration::days(179)),
        notes,
        suggested_pivots,
    };

    (report, timeline)
}

fn evaluate_country_stays(legs: &[ItineraryLeg]) -> Vec<CountryStayAlert> {
    let mut alerts = Vec::new();
    for leg in legs {
        if leg.exit_date < leg.entry_date {
            continue;
        }
        let stay_days = (leg.exit_date - leg.entry_date).num_days() + 1;
        let limit_days = leg.stay_limit_days.unwrap_or(90);
        if stay_days > limit_days {
            let overstay = stay_days - limit_days;
            alerts.push(CountryStayAlert {
                country_code: leg.country_code.clone(),
                country_name: leg.country_name.clone(),
                leg_id: leg.id.clone(),
                stay_days,
                limit_days,
                overstay_days: overstay,
                message: format!(
                    "Overstay in {}: {} days exceeds the {}-day single-stay limit ({} to {}).",
                    leg.country_name, stay_days, limit_days, leg.entry_date, leg.exit_date
                ),
            });
        }
    }
    alerts
}

fn evaluate_tax_residency(legs: &[ItineraryLeg]) -> Vec<TaxResidencyAlert> {
    // Track cumulative days per (country_code, year)
    let mut day_counts: BTreeMap<(String, i32), i64> = BTreeMap::new();
    let mut names: HashMap<String, String> = HashMap::new();

    for leg in legs {
        if leg.exit_date < leg.entry_date {
            continue;
        }
        names
            .entry(leg.country_code.clone())
            .or_insert_with(|| leg.country_name.clone());

        for year in leg.entry_date.year()..=leg.exit_date.year() {
            let y_start = NaiveDate::from_ymd_opt(year, 1, 1).unwrap();
            let y_end = NaiveDate::from_ymd_opt(year, 12, 31).unwrap();
            let overlap_start = leg.entry_date.max(y_start);
            let overlap_end = leg.exit_date.min(y_end);
            if overlap_start <= overlap_end {
                let days = (overlap_end - overlap_start).num_days() + 1;
                *day_counts.entry((leg.country_code.clone(), year)).or_insert(0) += days;
            }
        }
    }

    let mut alerts = Vec::new();
    for ((code, year), days) in day_counts {
        if days >= 150 {
            let country_name = names.get(&code).cloned().unwrap_or_else(|| code.clone());
            let (severity, message) = if days >= 183 {
                (
                    "critical".to_string(),
                    format!(
                        "Tax residency triggered in {} ({}): {} days meets/exceeds the 183-day statutory threshold.",
                        country_name, year, days
                    ),
                )
            } else {
                (
                    "warning".to_string(),
                    format!(
                        "Approaching tax residency in {} ({}): {} / 183 days accumulated.",
                        country_name, year, days
                    ),
                )
            };
            alerts.push(TaxResidencyAlert {
                country_code: code,
                country_name,
                year,
                days_in_year: days,
                threshold_days: 183,
                severity,
                message,
            });
        }
    }
    alerts
}

fn evaluate_passport_status(profile: Option<&UserProfileInput>) -> PassportStatus {
    let Some(p) = profile else {
        return PassportStatus {
            is_critical: false,
            is_warning: false,
            months_remaining: 999,
        };
    };
    let Some(expiry) = p.passport_expiry else {
        return PassportStatus {
            is_critical: false,
            is_warning: false,
            months_remaining: 999,
        };
    };

    let today = Utc::now().date_naive();
    let days_remaining = (expiry - today).num_days();
    let months_remaining = days_remaining / 30;

    PassportStatus {
        is_critical: months_remaining < 6,
        is_warning: months_remaining < p.passport_alert_threshold_months,
        months_remaining,
    }
}

fn evaluate_documents(
    legs: &[ItineraryLeg],
    profile: Option<&UserProfileInput>,
    visas: &[VisaInput],
) -> Vec<DocumentIssue> {
    let mut issues = Vec::new();

    for leg in legs {
        if let Some(p) = profile {
            if let Some(passport_expiry) = p.passport_expiry {
                let six_months_before = passport_expiry - Duration::days(180);
                let custom_before =
                    passport_expiry - Duration::days(p.passport_alert_threshold_months * 30);

                if leg.entry_date > passport_expiry {
                    issues.push(DocumentIssue {
                        id: leg.id.clone(),
                        issue_type: "passport".into(),
                        severity: "critical".into(),
                        message: format!(
                            "CRITICAL: Passport expired before entering {} (expires {}).",
                            leg.country_name, passport_expiry
                        ),
                    });
                } else if leg.exit_date > passport_expiry {
                    issues.push(DocumentIssue {
                        id: leg.id.clone(),
                        issue_type: "passport".into(),
                        severity: "critical".into(),
                        message: format!(
                            "CRITICAL: Passport expires DURING stay in {} (expires {}).",
                            leg.country_name, passport_expiry
                        ),
                    });
                } else if leg.entry_date > six_months_before {
                    issues.push(DocumentIssue {
                        id: leg.id.clone(),
                        issue_type: "passport".into(),
                        severity: "warning".into(),
                        message: format!(
                            "WARNING: Entry to {} is within 6 months of passport expiry ({}).",
                            leg.country_name, passport_expiry
                        ),
                    });
                } else if leg.entry_date > custom_before {
                    issues.push(DocumentIssue {
                        id: leg.id.clone(),
                        issue_type: "passport".into(),
                        severity: "warning".into(),
                        message: format!(
                            "ALERT: Entry to {} is within your {}-month passport alert threshold.",
                            leg.country_name, p.passport_alert_threshold_months
                        ),
                    });
                }
            }
        }

        let relevant_visas: Vec<&VisaInput> = visas
            .iter()
            .filter(|v| v.country_code.eq_ignore_ascii_case(&leg.country_code))
            .collect();
        if !relevant_visas.is_empty() {
            let has_valid = relevant_visas.iter().any(|v| v.expiry_date >= leg.exit_date);
            if !has_valid {
                issues.push(DocumentIssue {
                    id: leg.id.clone(),
                    issue_type: "visa".into(),
                    severity: "warning".into(),
                    message: format!(
                        "WARNING: Stored visa for {} expires before planned exit ({}).",
                        leg.country_name, leg.exit_date
                    ),
                });
            }
        }
    }

    issues
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::models::VisaResolveRequest;
    use crate::visa_matrix::resolve_visa;

    fn d(y: i32, m: u32, day: u32) -> NaiveDate {
        NaiveDate::from_ymd_opt(y, m, day).unwrap()
    }

    #[test]
    fn schengen_detects_overstay_with_safety_buffer() {
        let req = EvaluateComplianceRequest {
            itinerary: vec![
                ItineraryLeg {
                    id: "1".into(),
                    country_code: "FR".into(),
                    country_name: "France".into(),
                    entry_date: d(2026, 1, 1),
                    exit_date: d(2026, 2, 20), // 51 days
                    transport_type: "air".into(),
                    is_schengen: true,
                    stay_limit_days: Some(90),
                    estimated_cost: Some(0.0),
                },
                ItineraryLeg {
                    id: "2".into(),
                    country_code: "ES".into(),
                    country_name: "Spain".into(),
                    entry_date: d(2026, 3, 1),
                    exit_date: d(2026, 4, 15), // 46 days -> 97 days total in 180d
                    transport_type: "air".into(),
                    is_schengen: true,
                    stay_limit_days: Some(90),
                    estimated_cost: Some(0.0),
                },
            ],
            profile: None,
            visas: vec![],
            schengen_safety_buffer_days: 2,
        };
        let report = evaluate_compliance(&req);
        assert!(!report.is_compliant);
        assert_eq!(report.schengen.max_days_in_window, 97);
        assert_eq!(report.schengen.overstay_days, 9); // 97 - 88
        assert!(!report.schengen.suggested_pivots.is_empty());
    }

    #[test]
    fn tax_residency_detects_183_days() {
        let req = EvaluateComplianceRequest {
            itinerary: vec![ItineraryLeg {
                id: "1".into(),
                country_code: "GE".into(),
                country_name: "Georgia".into(),
                entry_date: d(2026, 1, 1),
                exit_date: d(2026, 7, 15), // 196 days
                transport_type: "air".into(),
                is_schengen: false,
                stay_limit_days: Some(365),
                estimated_cost: Some(0.0),
            }],
            profile: None,
            visas: vec![],
            schengen_safety_buffer_days: 2,
        };
        let report = evaluate_compliance(&req);
        assert_eq!(report.tax_residency_alerts.len(), 1);
        assert_eq!(report.tax_residency_alerts[0].severity, "critical");
    }

    #[test]
    fn multi_citizenship_selects_best_passport() {
        let res = resolve_visa(&VisaResolveRequest {
            citizenships: vec!["IN".into(), "US".into()],
            destination: "FR".into(),
        });
        assert_eq!(res.best_citizenship, "US");
        assert_eq!(res.requirement_type, "visa-free");
    }
}
