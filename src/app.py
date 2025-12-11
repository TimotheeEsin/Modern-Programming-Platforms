from flask import Flask, render_template, request, redirect, url_for, session, flash
import sqlite3
import os
import json
import xml.etree.ElementTree as ET
from datetime import datetime
from functools import wraps

app = Flask(__name__)
app.secret_key = 'your-secret-key-change-in-production'
app.config['DATABASE'] = 'test_app.db'
app.config['ITEMS_PER_PAGE'] = 10
app.config['LOG_FORMAT'] = 'text'  # text, xml, json
app.config['LOG_FILE'] = 'user_actions.log'

def get_db():
    """Получить соединение с БД"""
    conn = sqlite3.connect(app.config['DATABASE'])
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """Инициализация БД"""
    conn = get_db()
    cursor = conn.cursor()
    
    # Таблица вопросов
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            text TEXT NOT NULL,
            is_hidden INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Таблица вариантов ответов
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS answers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            is_correct INTEGER DEFAULT 0,
            FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE
        )
    ''')
    
    # Таблица результатов тестирования
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS test_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_name TEXT NOT NULL,
            question_id INTEGER NOT NULL,
            answer_ids TEXT NOT NULL,
            is_correct INTEGER DEFAULT 0,
            completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (question_id) REFERENCES questions(id)
        )
    ''')
    
    # Таблица логов действий
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS action_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT NOT NULL,
            user_name TEXT,
            details TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    conn.commit()
    conn.close()

def log_action(action, user_name=None, details=None):
    """Логирование действий пользователя"""
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    log_format = app.config['LOG_FORMAT']
    log_file = app.config['LOG_FILE']
    
    # Сохраняем в БД
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO action_logs (action, user_name, details)
        VALUES (?, ?, ?)
    ''', (action, user_name, json.dumps(details) if details else None))
    conn.commit()
    conn.close()
    
    # Сохраняем в файл
    log_data = {
        'timestamp': timestamp,
        'action': action,
        'user_name': user_name,
        'details': details
    }
    
    if log_format == 'json':
        log_entry = json.dumps(log_data, ensure_ascii=False) + '\n'
    elif log_format == 'xml':
        root = ET.Element('log_entry')
        ET.SubElement(root, 'timestamp').text = timestamp
        ET.SubElement(root, 'action').text = action
        if user_name:
            ET.SubElement(root, 'user_name').text = user_name
        if details:
            details_elem = ET.SubElement(root, 'details')
            for key, value in details.items():
                ET.SubElement(details_elem, key).text = str(value)
        log_entry = ET.tostring(root, encoding='unicode') + '\n'
    else:  # text
        log_entry = f"[{timestamp}] {action}"
        if user_name:
            log_entry += f" | User: {user_name}"
        if details:
            log_entry += f" | Details: {details}"
        log_entry += '\n'
    
    with open(log_file, 'a', encoding='utf-8') as f:
        f.write(log_entry)

def admin_required(f):
    """Декоратор для защиты админ-страниц"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('admin_logged_in'):
            flash('Требуется авторизация администратора', 'error')
            return redirect(url_for('admin_login'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/')
def index():
    """Главная страница"""
    return render_template('index.html')

@app.route('/start_test', methods=['GET', 'POST'])
def start_test():
    """Начало теста - ввод имени"""
    if request.method == 'POST':
        user_name = request.form.get('user_name', '').strip()
        if not user_name:
            flash('Пожалуйста, введите ваше имя', 'error')
            return render_template('start_test.html')
        
        session['user_name'] = user_name
        session['test_started'] = True
        session['answers'] = {}
        
        log_action('test_started', user_name, {'user_name': user_name})
        return redirect(url_for('take_test'))
    
    return render_template('start_test.html')

@app.route('/take_test')
def take_test():
    """Страница прохождения теста"""
    if not session.get('test_started'):
        return redirect(url_for('start_test'))
    
    conn = get_db()
    cursor = conn.cursor()
    # Получаем только не скрытые вопросы
    cursor.execute('''
        SELECT q.*, GROUP_CONCAT(a.id || ':' || a.text || ':' || a.is_correct, '||') as answers
        FROM questions q
        LEFT JOIN answers a ON q.id = a.question_id
        WHERE q.is_hidden = 0
        GROUP BY q.id
        ORDER BY q.id
    ''')
    questions = cursor.fetchall()
    conn.close()
    
    if not questions:
        flash('В тесте пока нет вопросов', 'info')
        return redirect(url_for('index'))
    
    # Парсим варианты ответов
    questions_data = []
    for q in questions:
        answers = []
        if q['answers']:
            for ans_str in q['answers'].split('||'):
                parts = ans_str.split(':')
                if len(parts) >= 3:
                    answers.append({
                        'id': parts[0],
                        'text': ':'.join(parts[1:-1]),
                        'is_correct': int(parts[-1])
                    })
        questions_data.append({
            'id': q['id'],
            'text': q['text'],
            'answers': answers
        })
    
    return render_template('take_test.html', questions=questions_data)

@app.route('/submit_test', methods=['POST'])
def submit_test():
    """Обработка ответов на тест"""
    if not session.get('test_started'):
        return redirect(url_for('start_test'))
    
    user_name = session.get('user_name')
    conn = get_db()
    cursor = conn.cursor()
    
    # Получаем все вопросы
    cursor.execute('SELECT id FROM questions WHERE is_hidden = 0')
    all_questions = [row['id'] for row in cursor.fetchall()]
    
    correct_count = 0
    total_count = len(all_questions)
    
    for question_id in all_questions:
        selected_answers = request.form.getlist(f'question_{question_id}')
        
        if not selected_answers:
            # Пользователь не ответил на вопрос
            cursor.execute('''
                INSERT INTO test_results (user_name, question_id, answer_ids, is_correct)
                VALUES (?, ?, ?, ?)
            ''', (user_name, question_id, '', 0))
            continue
        
        # Получаем правильные ответы для вопроса
        cursor.execute('''
            SELECT id FROM answers WHERE question_id = ? AND is_correct = 1
        ''', (question_id,))
        correct_answers = [str(row['id']) for row in cursor.fetchall()]
        
        # Проверяем правильность ответа
        selected_set = set(selected_answers)
        correct_set = set(correct_answers)
        is_correct = (selected_set == correct_set) and len(selected_set) > 0
        
        if is_correct:
            correct_count += 1
        
        # Сохраняем результат
        answer_ids_str = ','.join(selected_answers)
        cursor.execute('''
            INSERT INTO test_results (user_name, question_id, answer_ids, is_correct)
            VALUES (?, ?, ?, ?)
        ''', (user_name, question_id, answer_ids_str, 1 if is_correct else 0))
    
    conn.commit()
    conn.close()
    
    session['test_completed'] = True
    session['test_score'] = {'correct': correct_count, 'total': total_count}
    
    # Логируем завершение теста после закрытия соединения с БД
    log_action('test_completed', user_name, {
        'correct': correct_count,
        'total': total_count,
        'questions_answered': total_count
    })
    
    return redirect(url_for('results'))

@app.route('/results')
def results():
    """Страница результатов тестирования"""
    if not session.get('test_completed'):
        return redirect(url_for('index'))
    
    user_name = session.get('user_name')
    score = session.get('test_score', {'correct': 0, 'total': 0})
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT tr.*, q.text as question_text, tr.answer_ids
        FROM test_results tr
        JOIN questions q ON tr.question_id = q.id
        WHERE tr.user_name = ?
        ORDER BY tr.completed_at DESC
        LIMIT 100
    ''', (user_name,))
    results_data = cursor.fetchall()
    conn.close()
    
    log_action('results_viewed', user_name)
    
    return render_template('results.html', 
                         user_name=user_name, 
                         score=score, 
                         results=results_data)

# ========== АДМИН ПАНЕЛЬ ==========

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    """Авторизация администратора"""
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        
        if username == 'admin' and password == 'admin':
            session['admin_logged_in'] = True
            log_action('admin_login', 'admin')
            flash('Вы успешно авторизованы', 'success')
            return redirect(url_for('admin_questions'))
        else:
            flash('Неверный логин или пароль', 'error')
            log_action('admin_login_failed', username)
    
    return render_template('admin/login.html')

@app.route('/admin/logout')
@admin_required
def admin_logout():
    """Выход из админ-панели"""
    log_action('admin_logout', 'admin')
    session.pop('admin_logged_in', None)
    flash('Вы вышли из системы', 'info')
    return redirect(url_for('admin_login'))

@app.route('/admin/questions')
@admin_required
def admin_questions():
    """Просмотр всех вопросов (включая скрытые)"""
    page = request.args.get('page', 1, type=int)
    per_page = app.config['ITEMS_PER_PAGE']
    
    conn = get_db()
    cursor = conn.cursor()
    
    # Подсчет общего количества
    cursor.execute('SELECT COUNT(*) as count FROM questions')
    total = cursor.fetchone()['count']
    
    # Получение вопросов с пагинацией
    offset = (page - 1) * per_page
    cursor.execute('''
        SELECT q.*, GROUP_CONCAT(a.id || ':' || a.text || ':' || a.is_correct, '||') as answers
        FROM questions q
        LEFT JOIN answers a ON q.id = a.question_id
        GROUP BY q.id
        ORDER BY q.id DESC
        LIMIT ? OFFSET ?
    ''', (per_page, offset))
    questions = cursor.fetchall()
    conn.close()
    
    # Парсим варианты ответов
    questions_data = []
    for q in questions:
        answers = []
        if q['answers']:
            for ans_str in q['answers'].split('||'):
                parts = ans_str.split(':')
                if len(parts) >= 3:
                    answers.append({
                        'id': parts[0],
                        'text': ':'.join(parts[1:-1]),
                        'is_correct': int(parts[-1])
                    })
        questions_data.append({
            'id': q['id'],
            'text': q['text'],
            'is_hidden': bool(q['is_hidden']),
            'created_at': q['created_at'],
            'answers': answers
        })
    
    total_pages = (total + per_page - 1) // per_page
    
    log_action('admin_viewed_questions', 'admin')
    
    return render_template('admin/questions.html', 
                         questions=questions_data, 
                         page=page, 
                         total_pages=total_pages)

@app.route('/admin/questions/add', methods=['GET', 'POST'])
@admin_required
def admin_add_question():
    """Добавление нового вопроса"""
    if request.method == 'POST':
        question_text = request.form.get('question_text', '').strip()
        is_hidden = request.form.get('is_hidden') == 'on'
        answers_text = request.form.getlist('answer_text[]')
        answers_correct = request.form.getlist('answer_correct[]')
        
        if not question_text:
            flash('Введите текст вопроса', 'error')
            return render_template('admin/question_form.html')
        
        if not answers_text or not any(answers_text):
            flash('Добавьте хотя бы один вариант ответа', 'error')
            return render_template('admin/question_form.html')
        
        conn = get_db()
        cursor = conn.cursor()
        
        # Добавляем вопрос
        cursor.execute('''
            INSERT INTO questions (text, is_hidden)
            VALUES (?, ?)
        ''', (question_text, 1 if is_hidden else 0))
        question_id = cursor.lastrowid
        
        # Добавляем варианты ответов
        for i, answer_text in enumerate(answers_text):
            if answer_text.strip():
                is_correct = str(i) in answers_correct
                cursor.execute('''
                    INSERT INTO answers (question_id, text, is_correct)
                    VALUES (?, ?, ?)
                ''', (question_id, answer_text.strip(), 1 if is_correct else 0))
        
        conn.commit()
        conn.close()
        
        log_action('admin_added_question', 'admin', {
            'question_id': question_id,
            'question_text': question_text,
            'is_hidden': is_hidden
        })
        
        flash('Вопрос успешно добавлен', 'success')
        return redirect(url_for('admin_questions'))
    
    return render_template('admin/question_form.html')

@app.route('/admin/questions/<int:question_id>/edit', methods=['GET', 'POST'])
@admin_required
def admin_edit_question(question_id):
    """Редактирование вопроса"""
    conn = get_db()
    cursor = conn.cursor()
    
    if request.method == 'POST':
        question_text = request.form.get('question_text', '').strip()
        is_hidden = request.form.get('is_hidden') == 'on'
        answers_text = request.form.getlist('answer_text[]')
        answers_correct = request.form.getlist('answer_correct[]')
        
        if not question_text:
            flash('Введите текст вопроса', 'error')
            return redirect(url_for('admin_edit_question', question_id=question_id))
        
        # Обновляем вопрос
        cursor.execute('''
            UPDATE questions SET text = ?, is_hidden = ?
            WHERE id = ?
        ''', (question_text, 1 if is_hidden else 0, question_id))
        
        # Удаляем старые ответы
        cursor.execute('DELETE FROM answers WHERE question_id = ?', (question_id,))
        
        # Добавляем новые ответы
        for i, answer_text in enumerate(answers_text):
            if answer_text.strip():
                is_correct = str(i) in answers_correct
                cursor.execute('''
                    INSERT INTO answers (question_id, text, is_correct)
                    VALUES (?, ?, ?)
                ''', (question_id, answer_text.strip(), 1 if is_correct else 0))
        
        conn.commit()
        conn.close()
        
        log_action('admin_edited_question', 'admin', {'question_id': question_id})
        flash('Вопрос успешно обновлен', 'success')
        return redirect(url_for('admin_questions'))
    
    # GET запрос - показываем форму редактирования
    cursor.execute('SELECT * FROM questions WHERE id = ?', (question_id,))
    question = cursor.fetchone()
    
    if not question:
        conn.close()
        flash('Вопрос не найден', 'error')
        return redirect(url_for('admin_questions'))
    
    cursor.execute('SELECT * FROM answers WHERE question_id = ? ORDER BY id', (question_id,))
    answers = cursor.fetchall()
    conn.close()
    
    return render_template('admin/question_form.html', 
                         question=question, 
                         answers=answers)

@app.route('/admin/questions/<int:question_id>/delete', methods=['POST'])
@admin_required
def admin_delete_question(question_id):
    """Удаление вопроса"""
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute('SELECT text FROM questions WHERE id = ?', (question_id,))
    question = cursor.fetchone()
    
    if question:
        cursor.execute('DELETE FROM questions WHERE id = ?', (question_id,))
        conn.commit()
        log_action('admin_deleted_question', 'admin', {'question_id': question_id})
        flash('Вопрос успешно удален', 'success')
    else:
        flash('Вопрос не найден', 'error')
    
    conn.close()
    return redirect(url_for('admin_questions'))

@app.route('/admin/statistics')
@admin_required
def admin_statistics():
    """Статистика ответов на вопросы"""
    conn = get_db()
    cursor = conn.cursor()
    
    # Общая статистика
    cursor.execute('SELECT COUNT(DISTINCT user_name) as total_users FROM test_results')
    total_users = cursor.fetchone()['total_users']
    
    cursor.execute('SELECT COUNT(*) as total_attempts FROM test_results')
    total_attempts = cursor.fetchone()['total_attempts']
    
    # Статистика по вопросам
    cursor.execute('''
        SELECT 
            q.id,
            q.text,
            COUNT(tr.id) as total_answers,
            SUM(CASE WHEN tr.is_correct = 1 THEN 1 ELSE 0 END) as correct_answers,
            SUM(CASE WHEN tr.is_correct = 0 THEN 1 ELSE 0 END) as incorrect_answers
        FROM questions q
        LEFT JOIN test_results tr ON q.id = tr.question_id
        GROUP BY q.id, q.text
        ORDER BY q.id
    ''')
    question_stats_rows = cursor.fetchall()
    
    # Преобразуем Row объекты в словари для JSON сериализации
    question_stats = []
    for row in question_stats_rows:
        question_stats.append({
            'id': row['id'],
            'text': row['text'],
            'total_answers': row['total_answers'] or 0,
            'correct_answers': row['correct_answers'] or 0,
            'incorrect_answers': row['incorrect_answers'] or 0
        })
    
    # Статистика по пользователям
    cursor.execute('''
        SELECT 
            user_name,
            COUNT(*) as total_answers,
            SUM(CASE WHEN is_correct = 1 THEN 1 ELSE 0 END) as correct_answers
        FROM test_results
        GROUP BY user_name
        ORDER BY correct_answers DESC
        LIMIT 10
    ''')
    user_stats_rows = cursor.fetchall()
    
    # Преобразуем Row объекты в словари для JSON сериализации
    user_stats = []
    for row in user_stats_rows:
        user_stats.append({
            'user_name': row['user_name'],
            'total_answers': row['total_answers'] or 0,
            'correct_answers': row['correct_answers'] or 0
        })
    
    conn.close()
    
    log_action('admin_viewed_statistics', 'admin')
    
    return render_template('admin/statistics.html',
                         total_users=total_users,
                         total_attempts=total_attempts,
                         question_stats=question_stats,
                         user_stats=user_stats)

@app.route('/admin/logs')
@admin_required
def admin_logs():
    """Просмотр логов действий"""
    page = request.args.get('page', 1, type=int)
    per_page = app.config['ITEMS_PER_PAGE']
    log_format = request.args.get('format', app.config['LOG_FORMAT'])
    
    conn = get_db()
    cursor = conn.cursor()
    
    # Подсчет общего количества
    cursor.execute('SELECT COUNT(*) as count FROM action_logs')
    total = cursor.fetchone()['count']
    
    # Получение логов с пагинацией
    offset = (page - 1) * per_page
    cursor.execute('''
        SELECT * FROM action_logs
        ORDER BY created_at DESC
        LIMIT ? OFFSET ?
    ''', (per_page, offset))
    logs = cursor.fetchall()
    conn.close()
    
    total_pages = (total + per_page - 1) // per_page
    
    log_action('admin_viewed_logs', 'admin')
    
    return render_template('admin/logs.html',
                         logs=logs,
                         page=page,
                         total_pages=total_pages,
                         current_format=log_format)

@app.route('/admin/settings', methods=['GET', 'POST'])
@admin_required
def admin_settings():
    """Настройки приложения"""
    if request.method == 'POST':
        items_per_page = request.form.get('items_per_page', type=int)
        log_format = request.form.get('log_format', 'text')
        
        if items_per_page and items_per_page > 0:
            app.config['ITEMS_PER_PAGE'] = items_per_page
        
        if log_format in ['text', 'xml', 'json']:
            app.config['LOG_FORMAT'] = log_format
        
        log_action('admin_changed_settings', 'admin', {
            'items_per_page': items_per_page,
            'log_format': log_format
        })
        flash('Настройки успешно сохранены', 'success')
        return redirect(url_for('admin_settings'))
    
    return render_template('admin/settings.html',
                         items_per_page=app.config['ITEMS_PER_PAGE'],
                         log_format=app.config['LOG_FORMAT'])

if __name__ == '__main__':
    if not os.path.exists(app.config['DATABASE']):
        init_db()
    app.run(debug=True)
