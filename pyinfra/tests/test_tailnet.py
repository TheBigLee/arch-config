from lib.tailnet import LOGIN_SERVER, skip_message


def test_skip_message_names_feature_and_join_command():
    msg = skip_message("85_remote_desktop")
    assert msg.startswith("85_remote_desktop skipped")
    assert f"sudo tailscale up --login-server={LOGIN_SERVER}" in msg
