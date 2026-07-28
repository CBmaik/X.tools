import os
import sqlite3
from contextlib import contextmanager
from typing import Callable, Optional
from utils.logger import global_logger
from utils.path_manager import global_path_manager
from utils.base_classes import BaseFileHandler
from utils.async_utils import run_async


class DBFileHandler(BaseFileHandler):
    """SQLite数据库文件处理器，用于处理.db格式的设备文件"""

    def __init__(self):
        super().__init__()

    @contextmanager
    def get_connection(self, file_path):
        """获取数据库连接（每次创建新连接，用完自动关闭）

        Args:
            file_path: 数据库文件路径

        Yields:
            sqlite3.Connection: 数据库连接对象
        """
        conn = None
        try:
            # 每次创建新连接（避免跨线程共享导致的SQLite线程安全问题）
            conn = sqlite3.connect(file_path, timeout=30)
            conn.row_factory = sqlite3.Row
            
            # 启用WAL模式提升并发性能
            conn.execute('PRAGMA journal_mode=WAL')
            # 设置外键约束
            conn.execute('PRAGMA foreign_keys=ON')
            
            # 检查并创建缺失的表（兼容旧数据库文件）
            self._ensure_tables_exist(conn)
            
            yield conn
        except Exception as e:
            global_logger.error(f"获取数据库连接失败: {file_path}, 错误: {e}")
            raise
        finally:
            # 确保连接被正确关闭（避免连接泄漏和跨线程问题）
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass  # 连接关闭失败非致命，忽略即可

    def _ensure_tables_exist(self, conn):
        """确保所有必需的表都存在（用于兼容旧数据库文件）

        Args:
            conn: 数据库连接对象
        """
        try:
            cursor = conn.cursor()

            # 检查并创建 events 表
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='events'")
            if not cursor.fetchone():
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        _name TEXT DEFAULT '',
                        type TEXT DEFAULT '',
                        code TEXT DEFAULT '',
                        ts INTEGER DEFAULT 0,
                        expression TEXT DEFAULT '',
                        started INTEGER NOT NULL DEFAULT 0
                    )
                ''')
                global_logger.debug("已为旧数据库文件创建 events 表")
            else:
                cursor.execute("PRAGMA table_info(events)")
                event_columns = {str(row[1]).lower() for row in cursor.fetchall()}
                if "started" not in event_columns:
                    cursor.execute(
                        "ALTER TABLE events ADD COLUMN started INTEGER NOT NULL DEFAULT 0"
                    )

            # 检查并创建 event_out_params 表
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='event_out_params'")
            if not cursor.fetchone():
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS event_out_params (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        event_id INTEGER NOT NULL,
                        key TEXT DEFAULT '',
                        val TEXT DEFAULT '',
                        ts INTEGER DEFAULT 0,
                        FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE
                    )
                ''')
                cursor.execute('CREATE INDEX IF NOT EXISTS idx_event_out_params_event_id ON event_out_params(event_id)')
                global_logger.debug("已为旧数据库文件创建 event_out_params 表")

            # 检查并创建 services 表
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='services'")
            if not cursor.fetchone():
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS services (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        key TEXT NOT NULL,
                        val TEXT DEFAULT '',
                        ts INTEGER DEFAULT 0,
                        identifier TEXT DEFAULT '',
                        ServiceName TEXT DEFAULT ''
                    )
                ''')
                cursor.execute('CREATE INDEX IF NOT EXISTS idx_services_key ON services(key)')
                global_logger.debug("已为旧数据库文件创建 services 表")
            else:
                cursor.execute("PRAGMA table_info(services)")
                service_columns = {str(row[1]).lower() for row in cursor.fetchall()}
                if "servicename" not in service_columns:
                    cursor.execute("ALTER TABLE services ADD COLUMN ServiceName TEXT DEFAULT ''")

            # 检查并创建 param_config 表
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='param_config'")
            if not cursor.fetchone():
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS param_config (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        param_key TEXT NOT NULL UNIQUE,
                        param_value TEXT NOT NULL
                    )
                ''')
                global_logger.debug("已为旧数据库文件创建 param_config 表")

            # 检查并创建 point_sync 表（新增的表）
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='point_sync'")
            if not cursor.fetchone():
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS point_sync (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        point_key TEXT NOT NULL,
                        strategy TEXT DEFAULT '',
                        param INTEGER DEFAULT 0
                    )
                ''')
                cursor.execute('CREATE INDEX IF NOT EXISTS idx_point_sync_point_key ON point_sync(point_key)')
                global_logger.debug("已为旧数据库文件创建 point_sync 表")

            # 测点表：补充模型数据类型（用于「固定」值等 UI 校验）
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='points'")
            if cursor.fetchone():
                cursor.execute("PRAGMA table_info(points)")
                point_columns = {str(row[1]).lower() for row in cursor.fetchall()}
                if "data_type" not in point_columns:
                    cursor.execute(
                        "ALTER TABLE points ADD COLUMN data_type TEXT DEFAULT ''"
                    )
                    global_logger.debug("已为 points 表添加 data_type 列")

            conn.commit()
        except Exception as e:
            global_logger.error(f"检查并创建缺失表失败: {e}")

    @staticmethod
    def _init_database_schema(conn):
        """初始化数据库表结构"""
        cursor = conn.cursor()

        # 设备基本信息表
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS device_info (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dev_key TEXT NOT NULL,
                dev_sn TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # 测点数据表
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS points (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                _name TEXT NOT NULL,
                key TEXT NOT NULL UNIQUE,
                val TEXT DEFAULT '',
                ts INTEGER DEFAULT 0,
                unit TEXT DEFAULT '',
                read_write TEXT DEFAULT '',
                data_type TEXT DEFAULT ''
            )
        ''')
        # 为key字段创建索引以加速查询
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_points_key ON points(key)')

        # 事件数据表
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                _name TEXT DEFAULT '',
                type TEXT DEFAULT '',
                code TEXT DEFAULT '',
                ts INTEGER DEFAULT 0,
                expression TEXT DEFAULT '',
                started INTEGER NOT NULL DEFAULT 0
            )
        ''')
        cursor.execute("PRAGMA table_info(events)")
        _ev_cols = {str(row[1]).lower() for row in cursor.fetchall()}
        if "started" not in _ev_cols:
            cursor.execute(
                "ALTER TABLE events ADD COLUMN started INTEGER NOT NULL DEFAULT 0"
            )

        # 事件输出参数表
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS event_out_params (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL,
                key TEXT DEFAULT '',
                val TEXT DEFAULT '',
                ts INTEGER DEFAULT 0,
                FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE
            )
        ''')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_event_out_params_event_id ON event_out_params(event_id)')

        # 服务数据表
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS services (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key TEXT NOT NULL,
                val TEXT DEFAULT '',
                ts INTEGER DEFAULT 0,
                identifier TEXT DEFAULT '',
                ServiceName TEXT DEFAULT ''
            )
        ''')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_services_key ON services(key)')

        # 测点上报策略表（存储 points.north.sync 数据）
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS point_sync (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                point_key TEXT NOT NULL,
                strategy TEXT DEFAULT '',
                param INTEGER DEFAULT 0
            )
        ''')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_point_sync_point_key ON point_sync(point_key)')

        # 参数配置表
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS param_config (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                param_key TEXT NOT NULL UNIQUE,
                param_value TEXT NOT NULL
            )
        ''')

        conn.commit()
        global_logger.debug("数据库表结构初始化完成")

    @classmethod
    def create_new_db_file(cls, file_path, dev_key, dev_sn="", param_data=None):
        """创建新的DB文件

        Args:
            file_path: 文件路径
            dev_key: 设备密钥
            dev_sn: 设备序列号
            param_data: 参数配置数据

        Returns:
            bool: 创建是否成功
        """
        try:
            # 确保目录存在
            directory = os.path.dirname(file_path)
            if directory:
                global_path_manager.ensure_directory(directory)

            # 如果文件已存在，先删除
            if os.path.exists(file_path):
                os.remove(file_path)

            # 创建数据库连接并初始化表结构
            conn = sqlite3.connect(file_path)
            cls._init_database_schema(conn)

            # 插入设备基本信息
            cursor = conn.cursor()
            cursor.execute(
                'INSERT INTO device_info (dev_key, dev_sn) VALUES (?, ?)',
                (dev_key, dev_sn)
            )
            
            global_logger.info(f"创建DB文件: 写入devKey='{dev_key}', devSn='{dev_sn}' 到 {file_path}")

            # 插入默认的测点数据（设备连接状态）
            cursor.execute(
                '''INSERT INTO points (_name, key, val, read_write, data_type) VALUES (?, ?, ?, ?, ?)''',
                ('设备连接状态', '@online_status', '${fixed}:1', 'r', 'ENUM')
            )

            # 插入默认参数配置
            default_param = {
                "protocol": "ModbusRTU",
                "address": "000000241122",
                "baudRate": 19200,
                "dataBits": 8,
                "parityBit": "Even",
                "stopBit": 1,
                "port": "/dev/ttyS4"
            }

            final_param = param_data if param_data else default_param
            for key, value in final_param.items():
                cursor.execute(
                    'INSERT OR REPLACE INTO param_config (param_key, param_value) VALUES (?, ?)',
                    (str(key), str(value))
                )

            conn.commit()
            conn.close()

            global_logger.info(f"成功创建DB文件: {file_path}")
            return True

        except Exception as e:
            global_logger.error(f"创建DB文件失败: {file_path}, 错误: {e}")
            return False

    def read_db_file(self, file_path, page_size=None, page=1, table_name=None):
        """读取DB文件，返回与Excel相同格式的数据字典

        Args:
            file_path: 文件路径
            page_size: 每页数据量，None表示读取全部
            page: 页码，从1开始
            table_name: 只读取指定的表，None表示读取所有表

        Returns:
            dict: 包含数据和分页信息的数据字典
        """
        data = {
            'points': [],
            'events': [],
            'services': [],
            'devKey': '',
            'devSn': '',
            'param': {},
            'measurePoints': []
        }

        try:
            if not os.path.exists(file_path):
                global_logger.error(f"文件不存在: {file_path}")
                return data

            with self.get_connection(file_path) as conn:
                cursor = conn.cursor()

                # 读取设备基本信息
                if not table_name or table_name == 'Basic':
                    cursor.execute('SELECT dev_key, dev_sn FROM device_info LIMIT 1')
                    row = cursor.fetchone()
                    if row:
                        data['devKey'] = row['dev_key'] or ''
                        data['devSn'] = row['dev_sn'] or ''

                # 读取测点数据
                if not table_name or table_name == 'points':
                    base_query = 'SELECT * FROM points'
                    count_query = 'SELECT COUNT(*) FROM points'

                    if page_size:
                        total_count = cursor.execute(count_query).fetchone()[0]
                        offset = (page - 1) * page_size
                        query = f'{base_query} ORDER BY id LIMIT ? OFFSET ?'
                        cursor.execute(query, (page_size, offset))
                        
                        data['pagination'] = {
                            'total': total_count,
                            'page': page,
                            'page_size': page_size,
                            'total_pages': (total_count + page_size - 1) // page_size
                        }
                    else:
                        cursor.execute(base_query)

                    # 先读取所有测点的sync数据
                    cursor.execute('SELECT point_key, strategy, param FROM point_sync')
                    sync_data_map = {}
                    for sync_row in cursor.fetchall():
                        point_key = str(sync_row['point_key'])
                        if point_key not in sync_data_map:
                            sync_data_map[point_key] = []
                        sync_data_map[point_key].append({
                            'strategy': str(sync_row['strategy']),
                            'param': int(sync_row['param']) if sync_row['param'] else 0
                        })

                    cursor.execute(base_query)
                    for row in cursor.fetchall():
                        point_key = str(row['key'])
                        rk = row.keys()
                        dt = ''
                        if 'data_type' in rk and row['data_type'] is not None:
                            dt = str(row['data_type'])
                        point_item = {
                            '_name': str(row['_name']),
                            'key': point_key,
                            'val': str(row['val']) if row['val'] else '',
                            'ts': int(row['ts']) if row['ts'] else 0,
                            'unit': str(row['unit']) if row['unit'] else '',
                            'readWrite': str(row['read_write']) if row['read_write'] else '',
                            'dataType': dt,
                        }
                        # 添加sync数据（前端不展示，但保留数据闭环）
                        if point_key in sync_data_map:
                            point_item['sync'] = sync_data_map[point_key]
                        data['points'].append(point_item)

                # 读取事件数据
                if not table_name or table_name == 'events':
                    base_query = '''
                        SELECT e.*, GROUP_CONCAT(ep.key) as point_keys, 
                               GROUP_CONCAT(ep.val) as param_vals
                        FROM events e
                        LEFT JOIN event_out_params ep ON e.id = ep.event_id
                    '''
                    
                    if page_size:
                        count_query = 'SELECT COUNT(*) FROM events'
                        total_count = cursor.execute(count_query).fetchone()[0]
                        offset = (page - 1) * page_size
                        query = f'{base_query} GROUP BY e.id ORDER BY e.id LIMIT ? OFFSET ?'
                        cursor.execute(query, (page_size, offset))
                        
                        data['pagination'] = {
                            'total': total_count,
                            'page': page,
                            'page_size': page_size,
                            'total_pages': (total_count + page_size - 1) // page_size
                        }
                    else:
                        query = f'{base_query} GROUP BY e.id ORDER BY e.id'
                        cursor.execute(query)

                    for row in cursor.fetchall():
                        point_keys = row['point_keys'].split(',') if row['point_keys'] else []
                        param_vals = row['param_vals'].split(',') if row['param_vals'] else []
                        
                        out_params = []
                        for i, key in enumerate(point_keys):
                            if i < len(param_vals):
                                out_params.append({
                                    'key': key,
                                    'val': param_vals[i],
                                    'ts': int(row['ts']) if row['ts'] else 0
                                })

                        data['events'].append({
                            'type': str(row['type']) if row['type'] else '',
                            'code': str(row['code']) if row['code'] else '',
                            'ts': int(row['ts']) if row['ts'] else 0,
                            'outParams': out_params,
                            '_name': str(row['_name']) if row['_name'] else '',
                            'expression': str(row['expression']) if row['expression'] else '',
                            'started': bool(int(row['started'] or 0)) if 'started' in row.keys() else False,
                        })

                # 读取服务数据
                if not table_name or table_name == 'services':
                    base_query = 'SELECT * FROM services'
                    count_query = 'SELECT COUNT(*) FROM services'

                    if page_size:
                        total_count = cursor.execute(count_query).fetchone()[0]
                        offset = (page - 1) * page_size
                        query = f'{base_query} ORDER BY id LIMIT ? OFFSET ?'
                        cursor.execute(query, (page_size, offset))
                        
                        data['pagination'] = {
                            'total': total_count,
                            'page': page,
                            'page_size': page_size,
                            'total_pages': (total_count + page_size - 1) // page_size
                        }
                    else:
                        cursor.execute(base_query)

                    for row in cursor.fetchall():
                        data['services'].append({
                            'key': str(row['key']),
                            'val': str(row['val']) if row['val'] else '',
                            'ts': int(row['ts']) if row['ts'] else 0,
                            'identifier': str(row['identifier']) if row['identifier'] else '',
                            'ServiceName': str(row['ServiceName']) if row['ServiceName'] else ''
                        })

                # 读取参数配置
                if not table_name or table_name == 'param':
                    cursor.execute('SELECT param_key, param_value FROM param_config')
                    for row in cursor.fetchall():
                        data['param'][row['param_key']] = str(row['param_value'])

            return data

        except Exception as e:
            global_logger.error(f"读取DB文件失败: {file_path}, 错误: {e}")
            return data

    def read_db_file_async(self, file_path, page_size=None, page=1, table_name=None, callback: Optional[Callable[[dict], None]] = None) -> None:
        """异步读取DB文件
        
        Args:
            file_path: 文件路径
            page_size: 每页数据量，None表示读取全部
            page: 页码，从1开始
            table_name: 只读取指定的表，None表示读取所有表
            callback: 回调函数，接收结果字典
        """
        run_async(self.read_db_file, file_path, page_size, page, table_name, callback=callback)

    def get_points_data(self, file_path):
        """获取测点数据

        Args:
            file_path: 文件路径

        Returns:
            list: 测点数据列表
        """
        try:
            data = self.read_db_file(file_path, table_name='points')
            return data.get('points', [])
        except Exception as e:
            global_logger.error(f"获取测点数据失败: {file_path}, 错误: {e}")
            return []

    def get_points_data_async(self, file_path, callback: Optional[Callable[[list], None]] = None) -> None:
        """异步获取测点数据
        
        Args:
            file_path: 文件路径
            callback: 回调函数，接收测点数据列表
        """
        run_async(self.get_points_data, file_path, callback=callback)

    def get_events_data(self, file_path):
        """获取事件数据

        Args:
            file_path: 文件路径

        Returns:
            list: 事件数据列表
        """
        try:
            data = self.read_db_file(file_path, table_name='events')
            return data.get('events', [])
        except Exception as e:
            global_logger.error(f"获取事件数据失败: {file_path}, 错误: {e}")
            return []

    def get_events_data_async(self, file_path, callback: Optional[Callable[[list], None]] = None) -> None:
        """异步获取事件数据
        
        Args:
            file_path: 文件路径
            callback: 回调函数，接收事件数据列表
        """
        run_async(self.get_events_data, file_path, callback=callback)

    def get_services_data(self, file_path):
        """获取服务数据

        Args:
            file_path: 文件路径

        Returns:
            list: 服务数据列表
        """
        try:
            data = self.read_db_file(file_path, table_name='services')
            return data.get('services', [])
        except Exception as e:
            global_logger.error(f"获取服务数据失败: {file_path}, 错误: {e}")
            return []

    def get_services_data_async(self, file_path, callback: Optional[Callable[[list], None]] = None) -> None:
        """异步获取服务数据
        
        Args:
            file_path: 文件路径
            callback: 回调函数，接收服务数据列表
        """
        run_async(self.get_services_data, file_path, callback=callback)

    def update_db_file(self, file_path, updated_data, table_name=None):
        """更新DB文件中的数据

        Args:
            file_path: 文件路径
            updated_data: 更新的数据列表
            table_name: 表名（points/events/services），自动检测

        Returns:
            bool: 更新是否成功
        """
        try:
            if not updated_data:
                return True

            # 自动检测数据类型
            if not table_name:
                if updated_data and 'type' in updated_data[0] and 'code' in updated_data[0]:
                    table_name = 'events'
                elif updated_data and 'identifier' in updated_data[0]:
                    table_name = 'services'
                else:
                    table_name = 'points'

            # 读取现有数据用于比对（只针对points表）
            existing_data = {}
            if table_name == 'points':
                with self.get_connection(file_path) as read_conn:
                    read_cursor = read_conn.cursor()
                    read_cursor.execute(
                        'SELECT key, val, ts, unit, _name, data_type FROM points'
                    )
                    for row in read_cursor.fetchall():
                        rk = row.keys()
                        dt = ''
                        if 'data_type' in rk and row['data_type'] is not None:
                            dt = str(row['data_type'])
                        existing_data[str(row['key'])] = {
                            'val': str(row['val']) if row['val'] else '',
                            'ts': int(row['ts']) if row['ts'] else 0,
                            'unit': str(row['unit']) if row['unit'] else '',
                            '_name': str(row['_name']) if row['_name'] else '',
                            'data_type': dt,
                        }

            with self.get_connection(file_path) as conn:
                cursor = conn.cursor()

                if table_name == 'points':
                    # 清空现有数据（包括关联的sync数据）
                    cursor.execute('DELETE FROM point_sync')
                    cursor.execute('DELETE FROM points')
                    
                    # 批量插入新数据并记录变更
                    changed_items = []
                    for item in updated_data:
                        point_key = item.get('key', '')
                        cursor.execute('''
                            INSERT OR REPLACE INTO points (_name, key, val, ts, unit, read_write, data_type)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                        ''', (
                            item.get('_name', ''),
                            point_key,
                            item.get('val', ''),
                            int(item.get('ts', 0)),
                            item.get('unit', ''),
                            item.get('readWrite', ''),
                            str(item.get('dataType') or item.get('modelPointDataType') or ''),
                        ))
                        
                        # 处理sync数据
                        sync_data = item.get('sync', [])
                        if isinstance(sync_data, list):
                            for sync_item in sync_data:
                                if isinstance(sync_item, dict) and 'strategy' in sync_item:
                                    cursor.execute('''
                                        INSERT INTO point_sync (point_key, strategy, param)
                                        VALUES (?, ?, ?)
                                    ''', (
                                        point_key,
                                        sync_item.get('strategy', ''),
                                        int(sync_item.get('param', 0)) if sync_item.get('param') else 0
                                    ))

                        # 比对数据是否真正变更
                        if point_key in existing_data:
                            old_data = existing_data[point_key]
                            new_dt = str(
                                item.get('dataType')
                                or item.get('modelPointDataType')
                                or ''
                            )
                            if (str(item.get('val', '')) != old_data['val'] or
                                int(item.get('ts', 0)) != old_data['ts'] or
                                str(item.get('unit', '')) != old_data['unit'] or
                                str(item.get('_name', '')) != old_data['_name'] or
                                new_dt != old_data.get('data_type', '')):
                                changed_items.append(item)
                        else:
                            changed_items.append(item)

                elif table_name == 'events':
                    # 清空现有数据（级联删除out_params）
                    cursor.execute('DELETE FROM event_out_params')
                    cursor.execute('DELETE FROM events')
                    
                    # 批量插入新数据
                    for item in updated_data:
                        # 插入事件主记录
                        cursor.execute('''
                            INSERT INTO events (_name, type, code, ts, expression, started)
                            VALUES (?, ?, ?, ?, ?, ?)
                        ''', (
                            item.get('_name', ''),
                            item.get('eventType', item.get('type', '')),
                            item.get('identifier', item.get('code', '')),
                            int(item.get('ts', 0)),
                            item.get('expression', ''),
                            1 if item.get('started', item.get('is_started', False)) else 0,
                        ))
                        
                        event_id = cursor.lastrowid
                        
                        # 插入输出参数
                        out_params = item.get('outParams', [{}])
                        for param in out_params:
                            if isinstance(param, dict) and ('key' in param or 'val' in param):
                                cursor.execute('''
                                    INSERT INTO event_out_params (event_id, key, val, ts)
                                    VALUES (?, ?, ?, ?)
                                ''', (
                                    event_id,
                                    param.get('key', ''),
                                    param.get('val', ''),
                                    int(item.get('ts', 0))
                                ))

                elif table_name == 'services':
                    # 清空现有数据
                    cursor.execute('DELETE FROM services')
                    
                    # 批量插入新数据
                    for item in updated_data:
                        cursor.execute('''
                            INSERT INTO services (key, val, ts, identifier, ServiceName)
                            VALUES (?, ?, ?, ?, ?)
                        ''', (
                            item.get('key', ''),
                            item.get('val', ''),
                            int(item.get('ts', 0)),
                            item.get('identifier', ''),
                            item.get('ServiceName', '')
                        ))

                conn.commit()

                # ========== 数据变更日志记录 ==========
                file_name = os.path.basename(file_path)
                if table_name == 'points':
                    # 使用真正变更的数据记录日志
                    changed_keys = [item.get('key', '') for item in changed_items]
                    global_logger.debug(
                        f"[数据变更监控] [DB_WRITE] 文件={file_name}, 表={table_name}, "
                        f"变更数量={len(changed_keys)}, 变更keys={changed_keys[:5]}..."
                    )
                elif table_name != 'points' and (not table_name and updated_data and 'key' in updated_data[0]):
                    changed_keys = [item.get('key', '') for item in updated_data if item.get('key')]
                    global_logger.debug(
                        f"[数据变更监控] [DB_WRITE] 文件={file_name}, 表={table_name}, "
                        f"变更数量={len(changed_keys)}, 变更keys={changed_keys[:5]}..."
                    )
                # ========== 数据变更日志结束 ==========

                # ========== 数据变更通知（通道1）==========
                if table_name == 'points':
                    # 使用真正变更的数据发送通知
                    try:
                        from utils.data_change_notifier import global_data_change_notifier
                        
                        if len(changed_items) == 1:
                            # 单个测点变更：使用单行通知，传递完整数据
                            item = changed_items[0]
                            point_key = item.get('key', '')
                            updated_data_item = {
                                'val': item.get('val', ''),
                                'ts': int(item.get('ts', 0)),
                                'unit': item.get('unit', ''),
                                '_name': item.get('_name', '')
                            }
                            global_data_change_notifier.notify_data_changed(
                                file_path=file_path,
                                key=point_key,
                                data=updated_data_item
                            )
                        elif len(changed_items) > 1:
                            # 批量变更：对每个变更测点发送单行通知（包含完整数据）
                            for item in changed_items:
                                point_key = item.get('key', '')
                                updated_data_item = {
                                    'val': item.get('val', ''),
                                    'ts': int(item.get('ts', 0)),
                                    'unit': item.get('unit', ''),
                                    '_name': item.get('_name', '')
                                }
                                global_data_change_notifier.notify_data_changed(
                                    file_path=file_path,
                                    key=point_key,
                                    data=updated_data_item
                                )
                    except ImportError as import_err:
                        global_logger.debug(f"数据变更通知模块未加载（不影响保存）: {import_err}")
                    except Exception as notify_e:
                        global_logger.warning(f"数据变更通知失败（不影响保存）: {notify_e}")
                elif not table_name and updated_data and 'key' in updated_data[0]:
                    try:
                        from utils.data_change_notifier import global_data_change_notifier
                        changed_keys = [item.get('key', '') for item in updated_data if item.get('key')]
                        global_data_change_notifier.notify_batch_changed(
                            file_path=file_path,
                            keys=changed_keys
                        )
                    except ImportError as import_err:
                        global_logger.debug(f"数据变更通知模块未加载（不影响保存）: {import_err}")
                    except Exception as notify_e:
                        global_logger.warning(f"数据变更通知失败（不影响保存）: {notify_e}")
                # ========== 数据变更通知结束 ==========

                global_logger.info(f"成功更新DB文件: {file_path}, 表: {table_name}")
                return True

        except Exception as e:
            global_logger.error(f"更新DB文件失败: {file_path}, 错误: {e}")
            return False

    def update_db_file_async(self, file_path, updated_data, table_name=None, callback: Optional[Callable[[bool], None]] = None) -> None:
        """异步更新DB文件
        
        Args:
            file_path: 文件路径
            updated_data: 更新的数据列表
            table_name: 表名（points/events/services），自动检测
            callback: 回调函数，接收更新结果
        """
        run_async(self.update_db_file, file_path, updated_data, table_name, callback=callback)

    def update_single_row(self, file_path, row_data, table_name=None):
        """更新单行数据，而不是批量更新整个表

        Args:
            file_path: 文件路径
            row_data: 单行数据（字典格式）
            table_name: 表名（points/events/services），自动检测

        Returns:
            bool: 更新是否成功
        """
        try:
            if not row_data:
                return True

            if not table_name:
                if 'type' in row_data and 'code' in row_data:
                    table_name = 'events'
                elif 'identifier' in row_data:
                    table_name = 'services'
                else:
                    table_name = 'points'

            with self.get_connection(file_path) as conn:
                cursor = conn.cursor()

                if table_name == 'points':
                    point_key = row_data.get('key', '')
                    cursor.execute('''
                        UPDATE points SET _name = ?, key = ?, val = ?, ts = ?, unit = ?, read_write = ?, data_type = ?
                        WHERE key = ? AND ts = ?
                    ''', (
                        row_data.get('_name', ''),
                        point_key,
                        row_data.get('val', ''),
                        int(row_data.get('ts', 0)),
                        row_data.get('unit', ''),
                        row_data.get('readWrite', ''),
                        str(row_data.get('dataType') or row_data.get('modelPointDataType') or ''),
                        point_key,
                        int(row_data.get('ts', 0))
                    ))
                    
                    if cursor.rowcount == 0:
                        cursor.execute('DELETE FROM points WHERE key = ?', 
                                      (point_key,))
                        cursor.execute('''
                            INSERT INTO points (_name, key, val, ts, unit, read_write, data_type)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                        ''', (
                            row_data.get('_name', ''),
                            point_key,
                            row_data.get('val', ''),
                            int(row_data.get('ts', 0)),
                            row_data.get('unit', ''),
                            row_data.get('readWrite', ''),
                            str(row_data.get('dataType') or row_data.get('modelPointDataType') or ''),
                        ))
                    
                    # 处理sync数据
                    cursor.execute('DELETE FROM point_sync WHERE point_key = ?', (point_key,))
                    sync_data = row_data.get('sync', [])
                    if isinstance(sync_data, list):
                        for sync_item in sync_data:
                            if isinstance(sync_item, dict) and 'strategy' in sync_item:
                                cursor.execute('''
                                    INSERT INTO point_sync (point_key, strategy, param)
                                    VALUES (?, ?, ?)
                                ''', (
                                    point_key,
                                    sync_item.get('strategy', ''),
                                    int(sync_item.get('param', 0)) if sync_item.get('param') else 0
                                ))

                elif table_name == 'events':
                    event_code = row_data.get('identifier', row_data.get('code', ''))
                    cursor.execute('''
                        UPDATE events SET _name = ?, type = ?, code = ?, ts = ?, expression = ?, started = ?
                        WHERE code = ? AND ts = ?
                    ''', (
                        row_data.get('_name', ''),
                        row_data.get('eventType', row_data.get('type', '')),
                        event_code,
                        int(row_data.get('ts', 0)),
                        row_data.get('expression', ''),
                        1 if row_data.get('started', row_data.get('is_started', False)) else 0,
                        event_code,
                        int(row_data.get('ts', 0))
                    ))
                    
                    if cursor.rowcount == 0:
                        cursor.execute('''
                            INSERT INTO events (_name, type, code, ts, expression, started)
                            VALUES (?, ?, ?, ?, ?, ?)
                        ''', (
                            row_data.get('_name', ''),
                            row_data.get('eventType', row_data.get('type', '')),
                            event_code,
                            int(row_data.get('ts', 0)),
                            row_data.get('expression', ''),
                            1 if row_data.get('started', row_data.get('is_started', False)) else 0,
                        ))
                        
                        event_id = cursor.lastrowid
                    else:
                        cursor.execute('SELECT id FROM events WHERE code = ? AND ts = ?', 
                                      (event_code, int(row_data.get('ts', 0))))
                        event_id = cursor.fetchone()[0]
                    
                    cursor.execute('DELETE FROM event_out_params WHERE event_id = ?', (event_id,))
                    out_params = row_data.get('outParams', [{}])
                    for param in out_params:
                        if isinstance(param, dict) and ('key' in param or 'val' in param):
                            cursor.execute('''
                                INSERT INTO event_out_params (event_id, key, val, ts)
                                VALUES (?, ?, ?, ?)
                            ''', (
                                event_id,
                                param.get('key', ''),
                                param.get('val', ''),
                                int(row_data.get('ts', 0))
                            ))

                elif table_name == 'services':
                    identifier = row_data.get('identifier', '')
                    cursor.execute('''
                        UPDATE services SET key = ?, val = ?, ts = ?, identifier = ?, ServiceName = ?
                        WHERE identifier = ? AND ts = ?
                    ''', (
                        row_data.get('key', ''),
                        row_data.get('val', ''),
                        int(row_data.get('ts', 0)),
                        identifier,
                        row_data.get('ServiceName', ''),
                        identifier,
                        int(row_data.get('ts', 0))
                    ))
                    
                    if cursor.rowcount == 0:
                        cursor.execute('''
                            INSERT INTO services (key, val, ts, identifier, ServiceName)
                            VALUES (?, ?, ?, ?, ?)
                        ''', (
                            row_data.get('key', ''),
                            row_data.get('val', ''),
                            int(row_data.get('ts', 0)),
                            identifier,
                            row_data.get('ServiceName', '')
                        ))

                conn.commit()

                # ========== 数据变更日志记录 ==========
                file_name = os.path.basename(file_path)
                if table_name == 'points' or (not table_name and 'key' in row_data):
                    point_key = row_data.get('key', '')
                    updated_data = {
                        'val': row_data.get('val', ''),
                        'ts': int(row_data.get('ts', 0)),
                        'unit': row_data.get('unit', ''),
                        '_name': row_data.get('_name', '')
                    }
                    global_logger.debug(
                        f"[数据变更监控] [DB_WRITE] 文件={file_name}, 表={table_name}, "
                        f"key={point_key}, 变更数据={updated_data}"
                    )
                # ========== 数据变更日志结束 ==========

                # ========== 新增：发射数据变更通知（通道1）==========
                if table_name == 'points' or (not table_name and 'key' in row_data):
                    try:
                        from utils.data_change_notifier import global_data_change_notifier
                        point_key = row_data.get('key', '')
                        if point_key:
                            updated_data = {
                                'val': row_data.get('val', ''),
                                'ts': int(row_data.get('ts', 0)),
                                'unit': row_data.get('unit', ''),
                                '_name': row_data.get('_name', '')
                            }
                            global_data_change_notifier.notify_data_changed(
                                file_path=file_path,
                                key=point_key,
                                data=updated_data
                            )
                    except ImportError as import_err:
                        global_logger.debug(f"数据变更通知模块未加载（不影响保存）: {import_err}")
                    except Exception as notify_e:
                        global_logger.warning(f"数据变更通知失败（不影响保存）: {notify_e}")
                # ========== 新增结束 ==========

                global_logger.debug(f"成功更新单行数据: {file_path}, 表: {table_name}")
                return True

        except Exception as e:
            global_logger.error(f"更新单行数据失败: {file_path}, 错误: {e}")
            return False

    def update_db_file_info(self, old_file_path, new_file_path, new_dev_key, new_dev_sn="", param_data=None, tab_title=None):
        """更新DB文件信息

        Args:
            old_file_path: 原文件路径
            new_file_path: 新文件路径
            new_dev_key: 新设备密钥
            new_dev_sn: 新设备序列号
            param_data: 参数配置数据
            tab_title: 标签页标题

        Returns:
            bool: 更新是否成功
        """
        try:
            # 确保目录存在
            need_rename = old_file_path != new_file_path
            if need_rename:
                new_directory = os.path.dirname(new_file_path)
                if new_directory:
                    global_path_manager.ensure_directory(new_directory)

            with self.get_connection(old_file_path) as conn:
                cursor = conn.cursor()

                # 更新设备基本信息
                cursor.execute('UPDATE device_info SET dev_key = ?, dev_sn = ?, updated_at = CURRENT_TIMESTAMP',
                             (new_dev_key, new_dev_sn))

                # 更新参数配置
                if param_data:
                    cursor.execute('DELETE FROM param_config')
                    for key, value in param_data.items():
                        cursor.execute(
                            'INSERT OR REPLACE INTO param_config (param_key, param_value) VALUES (?, ?)',
                            (str(key), str(value))
                        )

                conn.commit()

            # 如果文件路径改变，在连接关闭后重命名文件（避免文件锁定问题）
            if need_rename:
                import shutil
                shutil.move(old_file_path, new_file_path)

            global_logger.info(f"成功更新DB文件信息: {old_file_path} -> {new_file_path}")
            return True

        except Exception as e:
            global_logger.error(f"更新DB文件信息失败: {old_file_path}, 错误: {e}")
            return False

    @staticmethod
    def get_file_info(file_path):
        """获取文件信息

        Args:
            file_path: 文件路径

        Returns:
            tuple: (points数量, events数量, services数量, devKey, devSn, 文件类型)
        """
        try:
            if not os.path.exists(file_path):
                return 0, 0, 0, "", "", 1

            try:
                conn = sqlite3.connect(f"file:{file_path}?mode=ro", uri=True)
            except Exception:
                conn = sqlite3.connect(file_path)
            cursor = conn.cursor()

            tables = {
                row[0]
                for row in cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }

            points_count = (
                cursor.execute("SELECT COUNT(*) FROM points").fetchone()[0]
                if "points" in tables else 0
            )
            events_count = (
                cursor.execute("SELECT COUNT(*) FROM events").fetchone()[0]
                if "events" in tables else 0
            )
            services_count = (
                cursor.execute("SELECT COUNT(*) FROM services").fetchone()[0]
                if "services" in tables else 0
            )

            dev_key = ""
            dev_sn = ""
            if "device_info" in tables:
                cursor.execute("SELECT dev_key, dev_sn FROM device_info LIMIT 1")
                row = cursor.fetchone()
                if row:
                    dev_key = row[0] or ""
                    dev_sn = row[1] or ""

            global_logger.debug(
                f"获取DB文件信息: {os.path.basename(file_path)} "
                f"devKey='{dev_key}', devSn='{dev_sn}'"
            )

            conn.close()

            return points_count, events_count, services_count, dev_key, dev_sn, 2

        except Exception as e:
            global_logger.error(f"获取DB文件信息失败: {file_path}, 错误: {e}")
            return 0, 0, 0, "", "", 1

    @staticmethod
    def _table_exists(cursor, table_name):
        """检查表是否存在"""
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table_name,))
        return cursor.fetchone() is not None


# 创建全局实例
global_db_handler = DBFileHandler()
