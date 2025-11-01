import requests
from bs4 import BeautifulSoup
import pandas as pd
import sqlite3 
import mysql.connector # Thư viện cho MySQL, cần phải cài đặt!
from io import StringIO # Đã thêm để khắc phục FutureWarning

# Tên file và cơ sở dữ liệu
file_output_csv = 'danh_sach_truy_na_lien_tuc.csv'
db_sqlite_name = 'truy_na_bca.db'
table_name = 'ds_truy_na_bca'

# --- CẤU HÌNH MYSQL (CẦN THAY ĐỔI) ---
MYSQL_CONFIG = {
    'host': 'localhost',      # VD: 'localhost'
    'user': 'root',        # VD: 'root'
    'password': '123456',  # VD: '123456'
    'database': 'ten_db' # Tên database đã tạo
}
# --------------------------------------

# --- 1. HÀM KẾT NỐI VÀ KHỞI TẠO DB (SQLITE & MYSQL) ---

def khoi_tao_db_sqlite():
    """Khởi tạo kết nối và cursor cho SQLite."""
    try:
        conn = sqlite3.connect(db_sqlite_name)
        cursor = conn.cursor()
        print(f"✅ Đã kết nối/tạo cơ sở dữ liệu SQLite: {db_sqlite_name}")
        return conn, cursor
    except Exception as e:
        print(f"❌ Lỗi khi kết nối SQLite: {e}")
        return None, None

def khoi_tao_db_mysql():
    """Khởi tạo kết nối và cursor cho MySQL."""
    try:
        conn = mysql.connector.connect(**MYSQL_CONFIG)
        cursor = conn.cursor()
        print(f"✅ Đã kết nối cơ sở dữ liệu MySQL: {MYSQL_CONFIG['database']}")
        return conn, cursor
    except mysql.connector.Error as err:
        print(f"❌ Lỗi khi kết nối MySQL: {err}")
        return None, None


def tao_bang_sql(cursor, db_type):
    """Tạo bảng chung cho SQLite hoặc MySQL, có thêm UNIQUE INDEX cho MySQL.
    
    Đã sửa: Thay thế dấu ngoặc kép (") bằng backtick (`) cho MySQL để tránh lỗi cú pháp.
    """
    
    # Cấu trúc cơ bản
    # Dùng dấu ngoặc kép cho phép bọc, sau đó chúng ta sẽ thay thế cho MySQL
    table_schema = """
        "STT" TEXT,
        "Họ tên đối tượng" TEXT,
        "Năm sinh" TEXT,
        "Nơi ĐKTT" TEXT,
        "Họ tên bố/mẹ" TEXT,
        "Tội danh" TEXT,
        "Số ngày QĐ" TEXT,
        "Đơn vị ra QĐ" TEXT
    """
    
    try:
        if db_type == 'sqlite':
            # Giữ nguyên cho SQLite (Dùng dấu ngoặc kép)
            cursor.execute(f"CREATE TABLE IF NOT EXISTS {table_name} ({table_schema})")
            print(f"✅ Đã tạo/kiểm tra bảng SQLite: {table_name}")
        
        elif db_type == 'mysql':
            
            # 💡 SỬA LỖI: Thay thế TEXT bằng VARCHAR(255) VÀ thay thế " bằng `
            mysql_schema_cols = table_schema.replace('TEXT', 'VARCHAR(255)').replace('"', '`')
            
            # 💡 SỬA LỖI: Thay thế " bằng ` trong UNIQUE INDEX
            # 💡 Thêm UNIQUE INDEX để định nghĩa trùng lặp
            # Tạo một UNIQUE KEY trên 3 cột: "Họ tên đối tượng", "Năm sinh", "Đơn vị ra QĐ". MySQL sẽ đảm bảo không có hai hàng nào có cùng giá trị trên cả 3 cột này.
            unique_index = 'UNIQUE KEY unique_person (`Họ tên đối tượng`, `Năm sinh`, `Đơn vị ra QĐ`)'
            
            cursor.execute(f"""
                CREATE TABLE IF NOT EXISTS {table_name} (
                    ID INT AUTO_INCREMENT PRIMARY KEY,
                    {mysql_schema_cols},
                    {unique_index}
                ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
            """)
            print(f"✅ Đã tạo/kiểm tra bảng MySQL (có UNIQUE INDEX): {table_name}")
            
    except Exception as e:
        print(f"❌ Lỗi khi tạo bảng {db_type.upper()}: {e}")


# --- 2. HÀM CHÈN DỮ LIỆU VÀO SQL ---
def chen_du_lieu_sql(conn, cursor, df, db_type):
    """Chèn dữ liệu vào SQLite hoặc MySQL, sử dụng ON DUPLICATE cho MySQL."""
    
    cols = df.columns.tolist()
    
    if db_type == 'sqlite':
        # Dùng dấu ngoặc kép ("") cho SQLite
        col_names = ', '.join([f'"{c}"' for c in cols])
        placeholders = ', '.join(['?' for _ in cols]) 
        sql_insert = f"INSERT INTO {table_name} ({col_names}) VALUES ({placeholders})"
        
    elif db_type == 'mysql':
        # 💡 SỬA LỖI: Dùng dấu backtick (`) cho MySQL
        col_names = ', '.join([f'`{c}`' for c in cols])
        placeholders = ', '.join(['%s' for _ in cols])
        
        # 💡 Tạo chuỗi cho phần ON DUPLICATE KEY UPDATE (Cũng dùng backtick)
        # Nếu trùng, chúng ta cập nhật tất cả các cột trừ khóa duy nhất
        update_cols = ', '.join([
            f'`{c}` = VALUES(`{c}`)' 
            for c in cols 
            if c not in ["Họ tên đối tượng", "Năm sinh", "Đơn vị ra QĐ"]
        ])
        
        sql_insert = (
            f"INSERT INTO {table_name} ({col_names}) VALUES ({placeholders}) "
            f"ON DUPLICATE KEY UPDATE {update_cols}"
        )
    
    data_to_insert = [tuple(row) for row in df.values]
    
    try:
        # Đối với MySQL, phải dùng commit=False khi dùng executemany
        # Nhưng ở đây ta dùng conn.commit() sau đó.
        cursor.executemany(sql_insert, data_to_insert)
        conn.commit() 

                
        # 💡 MySQL trả về số hàng bị ảnh hưởng. Nếu trùng lặp, nó tính là 2 (1 chèn + 1 update).
        # Ta sẽ chỉ trả về số lượng hàng cố gắng chèn/cập nhật.
        return len(data_to_insert)
        
    except Exception as e:
        print(f"   -> ❌ Lỗi khi chèn dữ liệu {db_type.upper()}: {e}")
        return 0

# --- 3. HÀM CHÍNH (ĐÃ CẬP NHẬT) ---
# Thêm tham số nhận các kết nối DB
def lay_danh_sach_postback_ghi_lien_tuc(url_base, conn_sqlite, cursor_sqlite, conn_mysql, cursor_mysql):
    
    session = requests.Session()
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }
    
    current_page = 1
    tong_so_doi_tuong = 0
    
    # 1. Lấy trang đầu tiên
    try:
        response = session.get(url_base, headers=headers, timeout=15)
        response.raise_for_status()
    except requests.RequestException as e:
        print(f"❌ Lỗi khi tải trang đầu tiên: {e}")
        return 0

    # Bắt đầu vòng lặp lấy dữ liệu
    while True:
        print(f"\n✅ Đang xử lý Trang {current_page}...")
        soup = BeautifulSoup(response.text, 'html.parser')
        
        df_new_data = None
        
        # --- A. Lấy dữ liệu bảng (Sử dụng StringIO để tránh FutureWarning) ---
        try:
            tables = pd.read_html(StringIO(response.text)) # ĐÃ SỬA: dùng StringIO
            if tables:
                main_table = tables[0]
                new_data = main_table.to_dict('records')
                
                if not new_data: 
                     print("➡️ Không còn dữ liệu mới. Hoàn tất cào.")
                     break
                
                df_new_data = pd.DataFrame(new_data)
                
            else:
                 if current_page > 1:
                     print("➡️ Không còn bảng HTML. Hoàn tất cào.")
                     break
        except ValueError:
            print(f"   -> Không tìm thấy bảng HTML trên Trang {current_page}.")
            if current_page > 1:
                 break
        except Exception as e:
            print(f"   -> ❌ Lỗi khi đọc bảng trang {current_page}: {e}. Dừng cào.")
            break
        
        if df_new_data is not None:
             # --- B. GHI VÀO CSV (Giữ nguyên) ---
            try:
                if current_page == 1:
                    df_new_data.to_csv(file_output_csv, index=False, encoding='utf-8-sig', mode='w', header=True)
                    print(f"   -> Đã ghi Trang {current_page} (CSV - Tạo file mới).")
                else:
                    df_new_data.to_csv(file_output_csv, index=False, encoding='utf-8-sig', mode='a', header=False)
                    print(f"   -> Đã ghi Trang {current_page} (CSV - Ghi nối thêm).")
            except Exception as e:
                print(f"   -> ❌ Lỗi khi ghi file CSV trang {current_page}: {e}.")

            # --- C. CHÈN VÀO SQLITE ---
            if conn_sqlite and cursor_sqlite:
                so_luong_chen_sqlite = chen_du_lieu_sql(conn_sqlite, cursor_sqlite, df_new_data, 'sqlite')
                print(f"   -> Đã chèn {so_luong_chen_sqlite} đối tượng vào SQLITE.")
                tong_so_doi_tuong += so_luong_chen_sqlite # Chỉ tính tổng số đối tượng được chèn một lần (từ SQLite)

            # --- D. CHÈN VÀO MYSQL ---
            if conn_mysql and cursor_mysql:
                so_luong_chen_mysql = chen_du_lieu_sql(conn_mysql, cursor_mysql, df_new_data, 'mysql')
                print(f"   -> Đã chèn {so_luong_chen_mysql} đối tượng vào MYSQL.")
        
        # --- E. Trích xuất các trường ẩn cho Postback tiếp theo ---
        try:
            viewstate = soup.find('input', {'id': '__VIEWSTATE'})['value']
            eventvalidation = soup.find('input', {'id': '__EVENTVALIDATION'})['value']
            viewstategenerator_tag = soup.find('input', {'id': '__VIEWSTATEGENERATOR'})
            viewstategenerator = viewstategenerator_tag['value'] if viewstategenerator_tag else ''
        except (TypeError, KeyError):
            print("   -> ❌ Không tìm thấy các trường ẩn (VIEWSTATE/EVENTVALIDATION). Dừng.")
            break

        current_page += 1
        
        # --- F. Chuẩn bị Post Data cho trang tiếp theo ---
        EVENT_TARGET_VALUE = 'ctl00$ContentPane$dnnWantedList$ctl00$dgList'
        EVENT_ARGUMENT_VALUE = f'Page${current_page}'
        
        post_data = {
            '__VIEWSTATE': viewstate,
            '__EVENTVALIDATION': eventvalidation,
            '__VIEWSTATEGENERATOR': viewstategenerator,
            '__EVENTTARGET': EVENT_TARGET_VALUE,
            '__EVENTARGUMENT': EVENT_ARGUMENT_VALUE
        }
        
        # 4. Gửi yêu cầu POST
        try:
            response = session.post(url_base, data=post_data, headers=headers, timeout=15)
            response.raise_for_status()
            
            # Kiểm tra nếu nội dung trang mới giống hệt trang cũ
            if response.text == soup.prettify():
                 print("➡️ Nội dung trang không đổi. Hoàn tất cào.")
                 break
                 
        except requests.RequestException as e:
            print(f"   -> ❌ Lỗi POST request trang {current_page}: {e}. Dừng cào.")
            break
        
    return tong_so_doi_tuong

# --- THỰC THI CHÍNH ---
URL = "https://truyna.bocongan.gov.vn/"

# 1. Khởi tạo kết nối DB SQLite và tạo bảng
conn_sqlite, cursor_sqlite = khoi_tao_db_sqlite()
if conn_sqlite:
    tao_bang_sql(cursor_sqlite, 'sqlite')

# 2. Khởi tạo kết nối DB MySQL và tạo bảng
conn_mysql, cursor_mysql = khoi_tao_db_mysql()
if conn_mysql:
    tao_bang_sql(cursor_mysql, 'mysql')

# 3. Bắt đầu quá trình cào
tong_so = lay_danh_sach_postback_ghi_lien_tuc(URL, conn_sqlite, cursor_sqlite, conn_mysql, cursor_mysql)

# 4. Đóng kết nối DB
if conn_sqlite:
    conn_sqlite.close()
if conn_mysql:
    conn_mysql.close()

print("\n" + "="*60)
print(f"KẾT QUẢ CUỐI CÙNG: Đã trích xuất tổng cộng {tong_so} đối tượng.")
print(f"|-> Dữ liệu đã được ghi liên tục vào file **{file_output_csv}**")
print(f"|-> Dữ liệu đã được chèn vào SQLITE DB **{db_sqlite_name}**")
print(f"|-> Dữ liệu đã được chèn vào MYSQL DB **{MYSQL_CONFIG.get('database', 'N/A')}**")
print("="*60)
