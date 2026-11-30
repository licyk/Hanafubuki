
#[test]
fn windows_conpty_registry_probe() {
    let mut command = request(vec![
        std::env::var("ComSpec").unwrap(),
        "/d".into(), "/c".into(), "set".into(), "HF87_SENTINEL".into(),
    ]);
    command.io_mode = crate::executor::ExecutorIoMode::Pty;
    command.cwd = Some(std::env::current_dir().unwrap().to_string_lossy().into_owned());
    command.env.insert("HF87_SENTINEL".into(), Some("preserved".into()));
    let child = run_and_wait(&ExecutorManager::default(), command, Duration::from_secs(15)).unwrap();
    assert_eq!(child.exit_code, Some(0));
    assert!(child.output.contains("HF87_SENTINEL=preserved"), "sentinel missing");
}
