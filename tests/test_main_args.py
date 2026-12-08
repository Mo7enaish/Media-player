import main

AR = "D:\\u0623\u0641\u0644\u0627\u0645 \u0639\u0631\u0628\u064a\\u0641\u064a\u0644\u0645 1.mkv"


def test_parse_args_path_and_selftest():
    assert main.parse_args(["7enaishPlayer.exe", AR]) == ([AR], None, 5.0)
    assert main.parse_args(["x", AR, "--selftest", "out dir", "--selftest-secs", "2.5"]) == ([AR], "out dir", 2.5)
    assert main.parse_args(["x", "--selftest", "o"]) == ([], "o", 5.0)
    assert main.parse_args(["x"]) == ([], None, 5.0)


def test_parse_args_directory_is_just_a_path():
    assert main.parse_args(["x", "D:\\Videos\\Show"]) == (["D:\\Videos\\Show"], None, 5.0)


def test_parse_args_several_paths_keep_order_and_unicode():
    assert main.parse_args(["x", "a.mkv", AR, "--selftest", "o", "D:\\Show"]) == (["a.mkv", AR, "D:\\Show"], "o", 5.0)


def test_unknown_flags_are_ignored_and_their_value_is_not_a_path():
    assert main.parse_args(["x", "--bogus=1", "a.mkv"]) == (["a.mkv"], None, 5.0)
    assert main.parse_args(["x", "--bogus", "value", "a.mkv"]) == (["a.mkv"], None, 5.0)   # value of an unknown flag: not an existing path


def test_unknown_flag_before_an_existing_path_keeps_the_path(tmp_path):
    assert main.parse_args(["x", "--bogus", str(tmp_path)]) == ([str(tmp_path)], None, 5.0)


def test_known_value_flags_consume_their_value():
    assert main.parse_args(["x", "-platform", "windows", "a.mkv"]) == (["a.mkv"], None, 5.0)
    assert main.parse_args(["x", "--style", "fusion", "a.mkv"]) == (["a.mkv"], None, 5.0)
    assert main.parse_args(["x", "--selftest=out", "a.mkv"]) == (["a.mkv"], "out", 5.0)
