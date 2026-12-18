"""Create fictional data only in the explicitly isolated local demo database."""
import os
os.environ['INVENTORY_DEMO'] = '1'
os.environ.setdefault('DATABASE_URL','postgresql://demo:demo@127.0.0.1:55432/inventory_demo?sslmode=disable')
from db import initialize_db, get_connection
from auth import seed_admin_account
from taxonomy import install_taxonomy


def seed():
    initialize_db()
    seed_admin_account()
    conn = get_connection()
    try:
        if os.environ.get('INVENTORY_SEED_ITEMS') == '0':
            print('Demo items and taxonomy seeding disabled; existing inventory preserved.')
            return
        install_taxonomy(conn)
        conn.commit()
        if conn.scalar('SELECT COUNT(*) FROM items'):
            print('Demo data already exists; nothing overwritten.')
            return
        location = conn.execute("INSERT INTO locations(location_name) VALUES ('Demo Lab') ON CONFLICT(location_name) DO UPDATE SET location_name=EXCLUDED.location_name RETURNING location_id").fetchone()['location_id']
        user = conn.execute("INSERT INTO users(name,role,email) VALUES ('Δοκιμαστικός Χρήστης','Researcher','demo@example.invalid') ON CONFLICT(email) DO UPDATE SET name=EXCLUDED.name RETURNING user_id").fetchone()['user_id']
        project = conn.execute("INSERT INTO projects(project_name,status) VALUES ('Demo Project','Active') RETURNING project_id").fetchone()['project_id']
        for i,(category,name,group) in enumerate([
            ('LAPTOP','Dell Latitude 5500','Βασικός εξοπλισμός'),
            ('LAPTOP','Dell Latitude 5500','Βασικός εξοπλισμός'),
            ('PC','Desktop Workstation','Βασικός εξοπλισμός'),
            ('DISPLAY','Οθόνη Samsung','Βασικός εξοπλισμός'),
            ('KEYBOARD','Logitech Keyboard','Βασικός εξοπλισμός'),
            ('3D PRINTER','Sindoh 3DWOX 2X','Βασικός εξοπλισμός'),
            ('RASPBERRY','Raspberry Pi 4','Δευτερεύων εξοπλισμός'),
            ('PC PART','Kingston RAM 16GB','Βασικός εξοπλισμός'),
            ('CABLE','HDMI Cable','Δευτερεύων εξοπλισμός'),
        ],1):
            cid = conn.execute('INSERT INTO categories(category_name,equipment_group) VALUES (?,?) ON CONFLICT(category_name) DO UPDATE SET equipment_group=EXCLUDED.equipment_group RETURNING category_id',(category,group)).fetchone()['category_id']
            conn.execute('''INSERT INTO items(internal_id,item_name,category,category_id,model,manufacturer_sn,condition,project_id,user_id,location_id,unit_price_ex_vat)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)''',(f'LAB-{i:03d}',name,category,cid,'Demo Model',f'DEMO-SN-{i:03d}','In Use' if i==1 else 'Available',project,user if i==1 else None,location,100.0))
        conn.commit()
        print('Fictional demo data created. Login: admin / admin')
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

if __name__ == '__main__':
    seed()
