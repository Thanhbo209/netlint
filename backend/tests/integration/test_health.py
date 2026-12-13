from app.main import get_health


def test_health():
    health = get_health()
    assert health == {"ready": True}

