#!/usr/bin/env python3
"""
Тесты для приложения тестирования
"""
import unittest
import os
import tempfile
import sqlite3
from app import app, init_db, get_db, log_action

class TestApp(unittest.TestCase):
    
    def setUp(self):
        """Настройка тестового окружения"""
        self.db_fd, app.config['DATABASE'] = tempfile.mkstemp()
        app.config['TESTING'] = True
        app.config['LOG_FILE'] = tempfile.mktemp()
        app.config['LOG_FORMAT'] = 'text'
        self.app = app.test_client()
        with app.app_context():
            init_db()
    
    def tearDown(self):
        """Очистка после тестов"""
        os.close(self.db_fd)
        os.unlink(app.config['DATABASE'])
        if os.path.exists(app.config['LOG_FILE']):
            os.unlink(app.config['LOG_FILE'])
    
    def test_index(self):
        """Тест главной страницы"""
        response = self.app.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Добро пожаловать'.encode('utf-8'), response.data)
    
    def test_start_test_get(self):
        """Тест страницы начала теста (GET)"""
        response = self.app.get('/start_test')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Введите ваше имя'.encode('utf-8'), response.data)
    
    def test_start_test_post(self):
        """Тест начала теста (POST)"""
        response = self.app.post('/start_test', data={'user_name': 'Test User'}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        with self.app.session_transaction() as sess:
            self.assertEqual(sess['user_name'], 'Test User')
            self.assertTrue(sess['test_started'])
    
    def test_admin_login_post_correct(self):
        """Тест входа в админку с правильными данными"""
        response = self.app.post('/admin/login', 
                                data={'username': 'admin', 'password': 'admin'}, 
                                follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        with self.app.session_transaction() as sess:
            self.assertTrue(sess.get('admin_logged_in'))
    
    def test_admin_login_post_incorrect(self):
        """Тест входа в админку с неправильными данными"""
        response = self.app.post('/admin/login', 
                                data={'username': 'admin', 'password': 'wrong'})
        self.assertEqual(response.status_code, 200)
        with self.app.session_transaction() as sess:
            self.assertFalse(sess.get('admin_logged_in'))
    
    def test_admin_questions_requires_auth(self):
        """Тест что админ-страницы требуют авторизации"""
        response = self.app.get('/admin/questions')
        self.assertEqual(response.status_code, 302)  # Редирект на логин
    
    def test_submit_test_no_db_lock(self):
        """Тест что завершение теста не вызывает блокировку БД"""
        # Создаем тестовые данные
        with app.app_context():
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute('INSERT INTO questions (text, is_hidden) VALUES (?, ?)', ('Test Question', 0))
            question_id = cursor.lastrowid
            cursor.execute('INSERT INTO answers (question_id, text, is_correct) VALUES (?, ?, ?)', 
                         (question_id, 'Answer 1', 1))
            cursor.execute('INSERT INTO answers (question_id, text, is_correct) VALUES (?, ?, ?)', 
                         (question_id, 'Answer 2', 0))
            conn.commit()
            conn.close()
        
        # Начинаем тест
        self.app.post('/start_test', data={'user_name': 'Test User'}, follow_redirects=True)
        
        # Завершаем тест - не должно быть блокировки БД
        response = self.app.post('/submit_test', 
                                data={f'question_{question_id}': ['1']}, 
                                follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        
        # Проверяем что результаты сохранились
        with app.app_context():
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM test_results WHERE user_name = ?', ('Test User',))
            results = cursor.fetchall()
            conn.close()
            self.assertGreater(len(results), 0)
    
    def test_statistics_json_serialization(self):
        """Тест что статистика корректно сериализуется в JSON"""
        # Авторизуемся как админ
        with self.app.session_transaction() as sess:
            sess['admin_logged_in'] = True
        
        # Создаем тестовые данные
        with app.app_context():
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute('INSERT INTO questions (text, is_hidden) VALUES (?, ?)', ('Test Question', 0))
            question_id = cursor.lastrowid
            cursor.execute('INSERT INTO answers (question_id, text, is_correct) VALUES (?, ?, ?)', 
                         (question_id, 'Answer 1', 1))
            conn.commit()
            conn.close()
        
        # Запрашиваем статистику - не должно быть ошибки сериализации
        response = self.app.get('/admin/statistics')
        self.assertEqual(response.status_code, 200)
        # Проверяем что страница содержит графики (Chart.js)
        self.assertIn(b'questionChart', response.data)
        self.assertIn(b'userChart', response.data)
    
    def test_log_action_no_db_lock(self):
        """Тест что логирование не вызывает блокировку БД при множественных вызовах"""
        with app.app_context():
            # Симулируем множественные вызовы логирования
            for i in range(10):
                log_action('test_action', 'test_user', {'iteration': i})
            
            # Проверяем что логи записались
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) as count FROM action_logs WHERE action = ?', ('test_action',))
            count = cursor.fetchone()['count']
            conn.close()
            self.assertEqual(count, 10)
    
    def test_add_question_with_auth(self):
        """Тест добавления вопроса с авторизацией"""
        with self.app.session_transaction() as sess:
            sess['admin_logged_in'] = True
        
        # GET запрос
        response = self.app.get('/admin/questions/add')
        self.assertEqual(response.status_code, 200)
        
        # POST запрос
        response = self.app.post('/admin/questions/add', data={
            'question_text': 'Test Question',
            'answer_text[]': ['Answer 1', 'Answer 2'],
            'answer_correct[]': ['0']
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        
        # Проверяем что вопрос добавлен
        with app.app_context():
            conn = get_db()
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM questions WHERE text = ?', ('Test Question',))
            question = cursor.fetchone()
            conn.close()
            self.assertIsNotNone(question)

if __name__ == '__main__':
    unittest.main()
