#!/usr/bin/env python3
"""
Скрипт для заполнения базы данных тестовыми данными
"""
import sqlite3
import sys
import os

# Добавляем путь к модулю app
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import get_db, init_db

def fill_test_data():
    """Заполнение БД тестовыми данными"""
    # Инициализируем БД если её нет
    if not os.path.exists('test_app.db'):
        init_db()
    
    conn = get_db()
    cursor = conn.cursor()
    
    # Проверяем, есть ли уже данные
    cursor.execute('SELECT COUNT(*) as count FROM questions')
    if cursor.fetchone()['count'] > 0:
        print("База данных уже содержит данные. Пропускаем заполнение.")
        conn.close()
        return
    
    # Тестовые вопросы
    questions_data = [
        {
            'text': 'Что такое Python?',
            'is_hidden': False,
            'answers': [
                {'text': 'Язык программирования', 'is_correct': True},
                {'text': 'Змея', 'is_correct': False},
                {'text': 'Фреймворк', 'is_correct': False},
                {'text': 'База данных', 'is_correct': False}
            ]
        },
        {
            'text': 'Какие из перечисленных типов данных являются встроенными в Python?',
            'is_hidden': False,
            'answers': [
                {'text': 'list', 'is_correct': True},
                {'text': 'dict', 'is_correct': True},
                {'text': 'array', 'is_correct': False},
                {'text': 'string', 'is_correct': False}
            ]
        },
        {
            'text': 'Что такое Flask?',
            'is_hidden': False,
            'answers': [
                {'text': 'Веб-фреймворк для Python', 'is_correct': True},
                {'text': 'База данных', 'is_correct': False},
                {'text': 'Язык программирования', 'is_correct': False},
                {'text': 'Библиотека для машинного обучения', 'is_correct': False}
            ]
        },
        {
            'text': 'Какой метод HTTP используется для получения данных?',
            'is_hidden': False,
            'answers': [
                {'text': 'GET', 'is_correct': True},
                {'text': 'POST', 'is_correct': False},
                {'text': 'PUT', 'is_correct': False},
                {'text': 'DELETE', 'is_correct': False}
            ]
        },
        {
            'text': 'Что такое SQLite?',
            'is_hidden': False,
            'answers': [
                {'text': 'Встроенная база данных', 'is_correct': True},
                {'text': 'Веб-сервер', 'is_correct': False},
                {'text': 'Язык программирования', 'is_correct': False},
                {'text': 'Фреймворк', 'is_correct': False}
            ]
        },
        {
            'text': 'Это скрытый вопрос для тестирования',
            'is_hidden': True,
            'answers': [
                {'text': 'Вариант 1', 'is_correct': True},
                {'text': 'Вариант 2', 'is_correct': False},
                {'text': 'Вариант 3', 'is_correct': False}
            ]
        }
    ]
    
    # Добавляем вопросы и ответы
    for q_data in questions_data:
        cursor.execute('''
            INSERT INTO questions (text, is_hidden)
            VALUES (?, ?)
        ''', (q_data['text'], 1 if q_data['is_hidden'] else 0))
        question_id = cursor.lastrowid
        
        for ans_data in q_data['answers']:
            cursor.execute('''
                INSERT INTO answers (question_id, text, is_correct)
                VALUES (?, ?, ?)
            ''', (question_id, ans_data['text'], 1 if ans_data['is_correct'] else 0))
    
    conn.commit()
    conn.close()
    
    print("Тестовые данные успешно добавлены в базу данных!")
    print(f"Добавлено вопросов: {len(questions_data)}")

if __name__ == '__main__':
    fill_test_data()
