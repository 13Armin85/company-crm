import pytest
from django.test import RequestFactory, override_settings
from plane.utils.host import base_host
from plane.authentication.utils.host import base_host as authentication_host

@pytest.mark.parametrize('host,secure,expected', [
    ('192.168.10.20:2026', False, 'http://192.168.10.20:2026'),
    ('192.168.10.20:2027', True, 'https://192.168.10.20:2027'),
    ('evil.example', True, 'http://192.168.10.20:2026'),
    ('192.168.10.20:4444', True, 'http://192.168.10.20:2026'),
])
@override_settings(ALLOWED_HOSTS=['*'], WEB_URL='http://192.168.10.20:2026', APP_BASE_URL='', CORS_ALLOWED_ORIGINS=['http://192.168.10.20:2026', 'https://192.168.10.20:2027'])
def test_login_preserves_only_the_explicitly_trusted_https_origin(host, secure, expected):
    request = RequestFactory().get('/auth/sign-in/', secure=secure, HTTP_HOST=host)
    assert base_host(request, is_app=True) == expected
    assert authentication_host(request, is_app=True) == expected

@override_settings(ALLOWED_HOSTS=['*'], WEB_URL='https://company.example', APP_BASE_URL='https://app.example', CORS_ALLOWED_ORIGINS=['https://company.example'])
def test_separate_app_origin_is_preserved():
    request = RequestFactory().get('/', secure=True, HTTP_HOST='company.example')
    assert base_host(request, is_app=True) == 'https://app.example'
