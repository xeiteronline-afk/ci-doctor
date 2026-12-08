import ci_doctor


def test_version_is_set():
    assert ci_doctor.__version__ == "9.9.9"


def test_hello_uses_given_name():
    assert ci_doctor.hello("Anna") == "Hello, Anna! CI Doctor is ready."
