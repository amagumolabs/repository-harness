use std::fs;
use std::process::Command;

#[test]
fn cli_installs_reports_and_diagnoses_a_fresh_core() {
    let root = tempfile::tempdir().unwrap();
    let binary = env!("CARGO_BIN_EXE_harness");

    let dry = Command::new(binary)
        .args(["install", "--directory"])
        .arg(root.path())
        .args(["--dry-run", "--json"])
        .output()
        .unwrap();
    assert!(
        dry.status.success(),
        "{}",
        String::from_utf8_lossy(&dry.stderr)
    );
    assert!(!root.path().join(".harness-core").exists());

    let install = Command::new(binary)
        .args(["install", "--directory"])
        .arg(root.path())
        .arg("--json")
        .output()
        .unwrap();
    assert!(
        install.status.success(),
        "{}",
        String::from_utf8_lossy(&install.stderr)
    );
    let output: serde_json::Value = serde_json::from_slice(&install.stdout).unwrap();
    assert_eq!(output["operation"], "install");
    assert_eq!(output["applied"], true);
    assert!(root.path().join("AGENTS.md").is_file());
    assert!(root.path().join(".harness-core/manifest.json").is_file());
    assert!(root.path().join(".harness-core/base/AGENTS.md").is_file());
    assert!(!root.path().join("harness.db").exists());

    let status = Command::new(binary)
        .args(["status", "--directory"])
        .arg(root.path())
        .arg("--json")
        .output()
        .unwrap();
    assert!(status.status.success());
    let status: serde_json::Value = serde_json::from_slice(&status.stdout).unwrap();
    assert_eq!(status["condition"], "current");

    let doctor = Command::new(binary)
        .args(["doctor", "--directory"])
        .arg(root.path())
        .arg("--json")
        .output()
        .unwrap();
    assert!(doctor.status.success());
    let doctor: serde_json::Value = serde_json::from_slice(&doctor.stdout).unwrap();
    assert_eq!(doctor["healthy"], true);
    let notice_names: Vec<&str> = doctor["notices"]
        .as_array()
        .unwrap()
        .iter()
        .map(|notice| notice["name"].as_str().unwrap())
        .collect();
    assert!(!notice_names.contains(&"agents_block"));
    assert!(!notice_names.contains(&"protocol_v1"));
    assert!(notice_names.contains(&"task_workflow"));
    assert!(notice_names.contains(&"claude_import"));
}

#[test]
fn doctor_notices_protocol_v1_leftovers_without_failing() {
    let root = tempfile::tempdir().unwrap();
    let binary = env!("CARGO_BIN_EXE_harness");
    let install = Command::new(binary)
        .args(["install", "--directory"])
        .arg(root.path())
        .output()
        .unwrap();
    assert!(install.status.success());
    fs::write(
        root.path().join("AGENTS.md"),
        "# Agents\n\n## Task Workflow\n\nUse the team flow.\n\n<!-- HARNESS:BEGIN -->\nRun scripts/bin/harness-cli query matrix.\n<!-- HARNESS:END -->\n",
    )
    .unwrap();
    fs::write(root.path().join("CLAUDE.md"), "@AGENTS.md\n").unwrap();
    fs::write(root.path().join("harness.db"), "legacy").unwrap();

    let doctor = Command::new(binary)
        .args(["doctor", "--directory"])
        .arg(root.path())
        .arg("--json")
        .output()
        .unwrap();
    assert!(doctor.status.success());
    let doctor: serde_json::Value = serde_json::from_slice(&doctor.stdout).unwrap();
    assert_eq!(doctor["healthy"], true);
    let notices = doctor["notices"].as_array().unwrap();
    let detail = |name: &str| {
        notices
            .iter()
            .find(|notice| notice["name"] == name)
            .map(|notice| notice["detail"].as_str().unwrap().to_owned())
    };
    assert!(detail("agents_block").unwrap().contains("differs"));
    let legacy = detail("protocol_v1").unwrap();
    assert!(legacy.contains("harness.db"));
    assert!(legacy.contains("AGENTS.md mentions harness-cli"));
    assert!(detail("task_workflow").is_none());
    assert!(detail("claude_import").is_none());
}

#[test]
fn install_migrates_an_existing_core_without_overwriting_consumer_content() {
    let root = tempfile::tempdir().unwrap();
    let agents = root.path().join("AGENTS.md");
    fs::write(&agents, "consumer-owned instructions\n").unwrap();
    let before = fs::read(&agents).unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_harness"))
        .args(["install", "--directory"])
        .arg(root.path())
        .arg("--json")
        .output()
        .unwrap();
    assert!(output.status.success());
    assert_eq!(fs::read(&agents).unwrap(), before);
    let output: serde_json::Value = serde_json::from_slice(&output.stdout).unwrap();
    assert_eq!(
        output["changes"]
            .as_array()
            .unwrap()
            .iter()
            .find(|change| change["path"] == "AGENTS.md")
            .unwrap()["kind"],
        "adopt"
    );
}
