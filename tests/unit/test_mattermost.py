import unittest
from unittest.mock import patch, MagicMock

from backend.notifications import mattermost


class TestMattermost(unittest.TestCase):
    def test_disabled_returns_false(self):
        with patch.object(mattermost, 'MATTERMOST_ENABLED', False):
            ok, detail = mattermost.send_dm('a@b.com', 'hi')
            self.assertFalse(ok)
            self.assertIn('yapılandırılmamış', detail)

    def test_missing_email_returns_false(self):
        with patch.object(mattermost, 'MATTERMOST_ENABLED', True):
            ok, detail = mattermost.send_dm('', 'hi')
            self.assertFalse(ok)
            self.assertIn('E-posta', detail)

    def test_send_dm_success(self):
        bot = MagicMock(status_code=200)
        bot.json.return_value = {'id': 'bot1'}
        target = MagicMock(status_code=200)
        target.json.return_value = {'id': 'user1'}
        channel = MagicMock(status_code=201)
        channel.json.return_value = {'id': 'chan1'}
        post = MagicMock(status_code=201)

        with patch.object(mattermost, 'MATTERMOST_ENABLED', True), \
             patch.object(mattermost, '_get', side_effect=[bot, target]), \
             patch.object(mattermost, '_post', side_effect=[channel, post]):
            ok, detail = mattermost.send_dm('a@b.com', 'hi')
            self.assertTrue(ok)
            self.assertEqual(detail, 'Gönderildi')

    def test_send_dm_user_not_found(self):
        bot = MagicMock(status_code=200)
        bot.json.return_value = {'id': 'bot1'}
        target = MagicMock(status_code=404)

        with patch.object(mattermost, 'MATTERMOST_ENABLED', True), \
             patch.object(mattermost, '_get', side_effect=[bot, target]):
            ok, detail = mattermost.send_dm('a@b.com', 'hi')
            self.assertFalse(ok)
            self.assertIn('bulunamadı', detail)


if __name__ == '__main__':
    unittest.main()
