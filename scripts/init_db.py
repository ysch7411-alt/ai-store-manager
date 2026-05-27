"""Database initialization script.

Creates the merchants table and inserts test data.

Run: python scripts/init_db.py
"""

import asyncio
import os
import sys

# Add project root to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from dotenv import load_dotenv
load_dotenv()

from app.merchant.repository import MerchantRepository
from app.merchant.models import Merchant

DATABASE_URL = os.getenv('DATABASE_URL', '')


TEST_MERCHANTS = [
    Merchant(
        name = ' 老易火锅 ',
        phone_number = '+ 8613800138001 ',
        category = '  餐饮 ',
        business_hours = '  周一至周日  10:00 - 22:00 ',
        address = '  成都市锦江区红星路 88  号 ',
        parking_info = '  店前有免费停车位  10 个 ',
        menu_or_services = '  主打重庆牛油火锅 ， 人均 80 元。招牌： 毛肚、黄喉、鸭肠、鲜切牛肉 ',
        booking_rules = '  接受预约 ， 留座保留 15  分钟。可预约当天及未来  7  天。 ',
        special_notes = '  高峰期等位约 30  分钟。有包间 ， 需要提前预约。 ',
        greeting_template = '  您好， 欢迎致电{name}！  这边是老易火锅 ， 请问有什么可以帮您？ ',
    ),
    Merchant(
        name = '  悦来客栈 ',
        phone_number = '+ 8613800138002 ',
        category = '  酒店 ',
        business_hours = '  24  小时营业 ',
        address = '  成都市武侯区科华北路  56 号 ',
        parking_info = '  地下停车场 ， 住客免费 ',
        menu_or_services = '  标间 / 大床房  /  套房。含早餐  / WIFI /  洗衣服务。 ',
        booking_rules = '  需提供入住日期、退房日期、房型、入住人姓名、电话。入住当天  18:00  前可免费取消。 ',
        special_notes = '  不接受宠物。可加床 ，  100 元 /  晚。 ',
        greeting_template = '  您好， 欢迎致电{name}！  请问需要预订房间吗？ ',
    ),
    Merchant(
        name = '  天天便利店 ',
        phone_number = '+ 8613800138003 ',
        category = '  零售 ',
        business_hours = '  每日  07:00 - 23:00 ',
        address = '  成都市青羊区人民中路  12  号 ',
        parking_info = '  路边停车位 ',
        menu_or_services = '  日常百货、零食饮料、烟酒、代收快递 ',
        booking_rules = '  不提供预约服务 ',
        special_notes = '  支持外卖配送 （ 美团  /  饿了么 ）。 ',
        greeting_template = '  您好， 天天便利店！  请问有什么可以帮您？ ',
    ),
]


async def main():
    if not DATABASE_URL:
        print('ERROR: DATABASE_URL environment variable not set')
        print('Set it in  .env  or  export   DATABASE_URL=postgresql: // ...')
        sys.exit(1)

    repo = MerchantRepository(DATABASE_URL)

    try:
        await repo.connect()
        print('Connected to database. Creating tables ...')

        for merchant in TEST_MERCHANTS:
            try:
                created = await repo.create(merchant)
                print(f'  ✓  Created: {created.name} (id={created.id}, phone={created.phone_number})')
            except Exception as e:
                print(f'  ✗   Failed to create {merchant.name}: {e}')

        # Verify
        active = await repo.get_all_active()
        print(f'\n  {len(active)} active merchants in database:')
        for m in active:
            print(f'    [{m.id}] {m.name} — {m.phone_number} ({m.category})')

    finally:
        await repo.close()
        print('Connection closed.')


if __name__ == '__main__':
    asyncio.run(main())
