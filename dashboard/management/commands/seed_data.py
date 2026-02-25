"""
Django Management Command to Seed Database with Sample Data

This command populates the database with realistic sample data for:
- Products (Fertilizers, Medicines, Seeds)
- Suppliers
- Customers
- Inventories
- Purchases with Items and Payments (FIFO inventory tracking)
- Sales with Items and Payments (FIFO consumption)

Usage:
    python manage.py seed_data
    python manage.py seed_data --clear  (clears existing data first)
    python manage.py seed_data --count=50  (creates 50 records of each)
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction, models
from django.contrib.auth import get_user_model
from django.utils import timezone
from decimal import Decimal
from datetime import timedelta
import random

from adjustments.models import SaleReturn, PurchaseReturn
from product.models import Product
from supplier.models import Supplier
from customer.models import Customer
from inventory.models import Inventory, Ledger
from purchase.models import Purchase, PurchaseItem, PurchasePayment
from sales.models import Sale, SaleItem, SalePayment

User = get_user_model()


class Command(BaseCommand):
    help = 'Seeds the database with sample data for testing and development'

    def add_arguments(self, parser):
        parser.add_argument(
            '--clear',
            action='store_true',
            help='Clear existing data before seeding',
        )
        parser.add_argument(
            '--count',
            type=int,
            default=30,
            help='Number of records to create for each model (default: 30)',
        )
        parser.add_argument(
            '--days',
            type=int,
            default=90,
            help='Number of days back to generate transactions (default: 90)',
        )

    def handle(self, *args, **options):
        self.stdout.write(self.style.WARNING('Starting database seeding...'))

        count = options['count']
        days_back = options['days']

        if options['clear']:
            self.stdout.write(self.style.WARNING('Clearing existing data...'))
            self.clear_data()
            self.stdout.write(self.style.SUCCESS('✓ Data cleared'))

        try:
            with transaction.atomic():
                self.stdout.write('\nCreating base data...')

                user = self.create_superuser()

                products = self.create_products()
                self.stdout.write(self.style.SUCCESS(f'✓ Created {len(products)} products'))

                suppliers = self.create_suppliers(count)
                self.stdout.write(self.style.SUCCESS(f'✓ Created {len(suppliers)} suppliers'))

                customers = self.create_customers(count)
                self.stdout.write(self.style.SUCCESS(f'✓ Created {len(customers)} customers'))

                inventories = self.create_inventories()
                self.stdout.write(self.style.SUCCESS(f'✓ Created {len(inventories)} inventories'))

                # self.stdout.write('\nGenerating purchase transactions...')
                # purchases = self.create_purchases(suppliers, inventories, products, count, days_back)
                # self.stdout.write(self.style.SUCCESS(f'✓ Created {len(purchases)} purchases'))
                #
                # self.stdout.write('\nGenerating sales transactions...')
                # sales = self.create_sales(customers, inventories, products, count * 2, days_back)
                # self.stdout.write(self.style.SUCCESS(f'✓ Created {len(sales)} sales'))

                self.print_summary(products, suppliers, customers, inventories,[],[])

        except Exception as e:
            self.stdout.write(self.style.ERROR(f'\n✗ Error: {str(e)}'))
            raise CommandError(f'Seeding failed: {str(e)}')

    def clear_data(self):
        """Clear existing data in dependency order"""
        PurchaseReturn.objects.all().delete()
        SaleReturn.objects.all().delete()
        SalePayment.objects.all().delete()
        SaleItem.objects.all().delete()
        Sale.objects.all().delete()

        PurchasePayment.objects.all().delete()
        PurchaseItem.objects.all().delete()
        Purchase.objects.all().delete()

        Ledger.objects.all().delete()

        Product.objects.all().delete()
        Supplier.objects.all().delete()
        Customer.objects.all().delete()
        Inventory.objects.all().delete()

    def create_superuser(self):
        """Create or get superuser"""
        user, created = User.objects.get_or_create(
            username='admin',
            defaults={
                'email': 'admin@fms.com',
                'is_staff': True,
                'is_superuser': True,
                'first_name': 'Admin',
                'last_name': 'User'
            }
        )
        if created:
            user.set_password('admin123')
            user.save()
            self.stdout.write(self.style.SUCCESS('✓ Created admin user (username: admin, password: admin123)'))
        return user

    def create_products(self):
        """Create products — no product_price on Product model, price lives on PurchaseItem/SaleItem"""
        products_data = [
            # Fertilizers
            ('NPK Fertilizer 20-20-20',         Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.KG),
            ('Urea Fertilizer',                  Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.FORTYKG),
            ('DAP (Diammonium Phosphate)',        Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.FORTYKG),
            ('Potash Fertilizer',                Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.KG),
            ('Calcium Nitrate',                  Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.KG),
            ('Ammonium Sulfate',                 Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.FORTYKG),
            ('Muriate of Potash (MOP)',          Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.KG),
            ('Single Super Phosphate (SSP)',     Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.FORTYKG),
            ('Compost Fertilizer',               Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.BAG),
            ('Micronutrient Mix',                Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.KG),

            # Medicines / Pesticides
            ('Glyphosate Herbicide',             Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.LITER),
            ('Imidacloprid Insecticide',         Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.BOTTLE),
            ('Mancozeb Fungicide',               Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.KG),
            ('Cypermethrin Insecticide',         Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.LITER),
            ('2,4-D Herbicide',                  Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.LITER),
            ('Chlorpyrifos Insecticide',         Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.LITER),
            ('Sulfur Fungicide',                 Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.KG),
            ('Deltamethrin Spray',               Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.BOTTLE),
            ('Copper Oxychloride',               Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.KG),
            ('Carbendazim Fungicide',            Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.LITER),

            # Seeds
            ('Wheat Seeds - Premium',            Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.KG),
            ('Corn Seeds - Hybrid',              Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.KG),
            ('Rice Seeds - Basmati',             Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.KG),
            ('Cotton Seeds - BT',                Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.PACKET),
            ('Sunflower Seeds',                  Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.KG),
            ('Tomato Seeds - Hybrid',            Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.PACKET),
            ('Chili Seeds',                      Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.PACKET),
            ('Cucumber Seeds',                   Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.PACKET),
            ('Onion Seeds',                      Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.PACKET),
            ('Spinach Seeds',                    Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.PACKET),
        ]

        # Representative base prices used only within the seeder for realistic data generation.
        # These are NOT stored on the Product model — they live on PurchaseItem.price.
        base_prices = {
            'NPK Fertilizer 20-20-20': Decimal('450.00'),
            'Urea Fertilizer': Decimal('2800.00'),
            'DAP (Diammonium Phosphate)': Decimal('3200.00'),
            'Potash Fertilizer': Decimal('380.00'),
            'Calcium Nitrate': Decimal('420.00'),
            'Ammonium Sulfate': Decimal('2600.00'),
            'Muriate of Potash (MOP)': Decimal('360.00'),
            'Single Super Phosphate (SSP)': Decimal('2400.00'),
            'Compost Fertilizer': Decimal('180.00'),
            'Micronutrient Mix': Decimal('890.00'),
            'Glyphosate Herbicide': Decimal('1200.00'),
            'Imidacloprid Insecticide': Decimal('850.00'),
            'Mancozeb Fungicide': Decimal('920.00'),
            'Cypermethrin Insecticide': Decimal('1100.00'),
            '2,4-D Herbicide': Decimal('980.00'),
            'Chlorpyrifos Insecticide': Decimal('1050.00'),
            'Sulfur Fungicide': Decimal('680.00'),
            'Deltamethrin Spray': Decimal('780.00'),
            'Copper Oxychloride': Decimal('720.00'),
            'Carbendazim Fungicide': Decimal('1150.00'),
            'Wheat Seeds - Premium': Decimal('95.00'),
            'Corn Seeds - Hybrid': Decimal('320.00'),
            'Rice Seeds - Basmati': Decimal('180.00'),
            'Cotton Seeds - BT': Decimal('450.00'),
            'Sunflower Seeds': Decimal('240.00'),
            'Tomato Seeds - Hybrid': Decimal('280.00'),
            'Chili Seeds': Decimal('220.00'),
            'Cucumber Seeds': Decimal('190.00'),
            'Onion Seeds': Decimal('210.00'),
            'Spinach Seeds': Decimal('160.00'),
        }

        products = []
        for name, category, unit in products_data[:2]:
            product, created = Product.objects.get_or_create(
                product_name=name,
                defaults={
                    'product_category': category,
                    'unit_of_measure': unit,
                    'is_active': True,
                    'quantity': 0,  # Updated by Ledger.recalculate_product_quantity
                }
            )
            # Attach seeder-only base price so create_purchases can reference it
            product._base_price = base_prices.get(name, Decimal('500.00'))
            products.append(product)

        return products

    def create_suppliers(self, count):
        """Create supplier companies"""
        supplier_names = [
            'Fauji Fertilizer Company Ltd',
            'Engro Fertilizers Limited',
            'Fatima Fertilizer Company',
            'Syngenta Pakistan',
            'Bayer CropScience Pakistan',
            'Four Brothers Seeds',
            'Guard Agriculture',
            'FMC Pakistan',
            'Ali Akbar Group',
            'National Fertilizer Corporation',
            'Pak-Arab Fertilizers',
            'Dawood Hercules Corporation',
            'ICI Pakistan',
            'Pioneer Seed Company',
            'Auriga Seeds',
            'Monsanto Pakistan',
            'BASF Pakistan',
            'Dow AgroSciences',
            'Evyol Group',
            'Green Life Fertilizers',
        ]

        cities = ['Karachi', 'Lahore', 'Faisalabad', 'Multan', 'Gujranwala',
                  'Islamabad', 'Rawalpindi', 'Peshawar', 'Sialkot', 'Hyderabad']

        suppliers = []
        for name in supplier_names[:2]:
            supplier, _ = Supplier.objects.get_or_create(
                name=name,
                defaults={
                    'phone': f'0{random.randint(300, 349)}-{random.randint(1000000, 9999999)}',
                    'email': f'{name.lower().replace(" ", ".")}@company.com',
                    'address': f'{random.randint(1, 999)} Industrial Area, {random.choice(cities)}, Pakistan',
                    'is_active': True,
                }
            )
            suppliers.append(supplier)

        return suppliers

    def create_customers(self, count):
        """Create customer accounts"""
        first_names = ['Ahmed', 'Ali', 'Hassan', 'Muhammad', 'Usman', 'Bilal', 'Imran', 'Farhan',
                       'Kamran', 'Naveed', 'Shahid', 'Tariq', 'Rashid', 'Khalid', 'Nasir']
        last_names = ['Khan', 'Ahmed', 'Malik', 'Sheikh', 'Hussain', 'Ali', 'Raza', 'Butt',
                      'Chaudhry', 'Iqbal', 'Aslam', 'Jamil', 'Farooq', 'Sadiq', 'Hameed']
        business_types = ['Farms', 'Agriculture', 'Traders', 'Agro Enterprises', 'Farming Co.']

        cities = ['Gujranwala', 'Sialkot', 'Gujrat', 'Mandi Bahauddin', 'Hafizabad',
                  'Wazirabad', 'Narowal', 'Kamoke', 'Daska', 'Pasrur']

        customers = []
        for _ in range(count) [:3]:
            first = random.choice(first_names)
            last = random.choice(last_names)
            business = random.choice(business_types)
            name = f'{first} {last} {business}'

            customer, _ = Customer.objects.get_or_create(
                name=name,
                defaults={
                    'phone': f'0{random.randint(300, 349)}-{random.randint(1000000, 9999999)}',
                    'address': (
                        f'Village {random.choice(["Kot", "Chak", "Mauza"])} '
                        f'{random.randint(1, 99)}, {random.choice(cities)}, Punjab'
                    ),
                    'current_balance': '0.00',
                    'is_active': True,
                }
            )
            customers.append(customer)

        return customers

    def create_inventories(self):
        """Create inventory locations"""
        inventories_data = [
            ('Main Warehouse Gujranwala', 'GT Road, Industrial Area, Gujranwala', 'Primary storage facility'),
            ('Sialkot Branch',            'Daska Road, Sialkot',                  'Branch warehouse for Sialkot region'),
            ('Gujrat Depot',              'Main Bazar, Gujrat',                   'Distribution point for Gujrat district'),
        ]

        inventories = []
        for name, location, description in inventories_data[:1]:
            inventory, _ = Inventory.objects.get_or_create(
                inventory_name=name,
                defaults={'location': location, 'description': description}
            )
            inventories.append(inventory)

        return inventories

    def create_purchases(self, suppliers, inventories, products, count, days_back):
        """Create purchase orders with FIFO ledger entries"""
        purchases = []
        today = timezone.now().date()

        payment_methods = [
            PurchasePayment.PaymentMethod.CASH,
            PurchasePayment.PaymentMethod.CHEQUE,
            PurchasePayment.PaymentMethod.ONLINE,
        ]

        for i in range(count):
            days_ago = random.randint(0, days_back)
            purchase_date = today - timedelta(days=days_ago)

            supplier = random.choice(suppliers)
            inventory = random.choice(inventories)

            # 80% full, 15% partial, 5% pending
            rand = random.random()
            if rand < 0.80:
                payment_status = Purchase.PaymentStatus.FULL
            elif rand < 0.95:
                payment_status = Purchase.PaymentStatus.PARTIAL
            else:
                payment_status = Purchase.PaymentStatus.PENDING

            invoice_number = f'INV-{purchase_date.year}-{random.randint(1000, 9999)}'

            # Purchase has no payment_method — that lives on PurchasePayment
            purchase = Purchase.objects.create(
                supplier=supplier,
                inventory=inventory,
                purchase_date=purchase_date,
                payment_status=payment_status,
                invoice_number=invoice_number,
                discount=Decimal(str(random.randint(0, 5000))),
                subtotal=Decimal('0'),
                total=Decimal('0'),
            )

            # Add 2–5 items
            num_items = random.randint(2, 5)
            selected_products = random.sample(products, num_items)

            subtotal = Decimal('0')
            for product in selected_products:
                quantity = random.randint(10, 100)

                # Vary around the seeder base price (±5 %)
                base_price = getattr(product, '_base_price', Decimal('500.00'))
                price = (base_price * Decimal(str(random.uniform(0.95, 1.05)))).quantize(Decimal('0.01'))

                PurchaseItem.objects.create(
                    purchase=purchase,
                    product=product,
                    quantity=quantity,
                    price=price,
                )

                # PURCHASE ledger entry — stock in, entry_type explicitly set
                Ledger.objects.create(
                    inventory=inventory,
                    product=product,
                    entry_type=Ledger.EntryType.PURCHASE,
                    purchase=purchase,
                    sale=None,
                    adjustment=None,
                    quantity=quantity,          # positive = stock in
                    unit_price=price,
                    total_price=quantity * price,
                    remaining_quantity=quantity, # FIFO batch starts full
                )

                subtotal += quantity * price

            # Finalise totals (discount must not exceed subtotal)
            discount = min(purchase.discount, subtotal)
            purchase.subtotal = subtotal
            purchase.discount = discount
            purchase.total = subtotal - discount
            purchase.save(update_fields=['subtotal', 'discount', 'total'])

            # Create payment record(s)
            if payment_status != Purchase.PaymentStatus.PENDING:
                if payment_status == Purchase.PaymentStatus.FULL:
                    amount_paid = purchase.total
                else:
                    amount_paid = (
                        purchase.total * Decimal(str(random.uniform(0.3, 0.7)))
                    ).quantize(Decimal('0.01'))

                PurchasePayment.objects.create(
                    purchase=purchase,
                    payment_date=purchase_date,
                    amount_paid=amount_paid,
                    payment_method=random.choice(payment_methods),
                )

            # Recalculate product quantities from ledger
            for product in selected_products:
                Ledger.recalculate_product_quantity(product)

            purchases.append(purchase)

        return purchases

    def create_sales(self, customers, inventories, products, count, days_back):
        """Create sales with FIFO consumption"""
        sales = []
        today = timezone.now().date()
        min_days_ago = min(30, days_back - 10)

        payment_methods = [
            SalePayment.PaymentMethod.CASH,
            SalePayment.PaymentMethod.CHEQUE,
            SalePayment.PaymentMethod.ONLINE,
        ]

        for _ in range(count):
            days_ago = random.randint(0, min_days_ago)
            sale_date = today - timedelta(days=days_ago)

            customer = random.choice(customers)
            inventory = random.choice(inventories)

            # 70% full, 20% partial, 10% pending
            rand = random.random()
            if rand < 0.70:
                payment_status = Sale.PaymentStatus.FULL
            elif rand < 0.90:
                payment_status = Sale.PaymentStatus.PARTIAL
            else:
                payment_status = Sale.PaymentStatus.PENDING

            sale = Sale.objects.create(
                customer=customer,
                inventory=inventory,
                sale_date=sale_date,
                payment_status=payment_status,
                discount=Decimal(str(random.randint(0, 2000))),
                subtotal=Decimal('0'),
                total=Decimal('0'),
            )

            num_items = random.randint(1, 4)
            selected_products = random.sample(products, num_items)

            subtotal = Decimal('0')
            for product in selected_products:
                # Check available FIFO batches for this product+inventory
                available_batches = Ledger.get_available_batches(product, inventory)
                total_available = sum(b.remaining_quantity for b in available_batches)

                if total_available <= 0:
                    continue

                # Sell 10–50 % of available stock, capped at 20 units
                max_qty = min(int(total_available * 0.5), 20)
                if max_qty < 1:
                    max_qty = min(total_available, 5)

                quantity = random.randint(1, max(1, max_qty))

                # --- FIFO consumption ---
                remaining_to_sell = quantity
                total_cost = Decimal('0')

                for batch in available_batches:
                    if remaining_to_sell <= 0:
                        break

                    take = min(batch.remaining_quantity, remaining_to_sell)
                    batch.remaining_quantity -= take
                    batch.save(update_fields=['remaining_quantity'])

                    # SALE ledger entry — stock out, linked back to source batch
                    Ledger.objects.create(
                        inventory=inventory,
                        product=product,
                        entry_type=Ledger.EntryType.SALE,
                        sale=sale,
                        purchase=None,
                        adjustment=None,
                        source_purchase_ledger=batch,
                        quantity=-take,             # negative = stock out
                        unit_price=batch.unit_price,
                        total_price=take * batch.unit_price,
                        remaining_quantity=0,       # always 0 on SALE entries
                    )

                    total_cost += take * batch.unit_price
                    remaining_to_sell -= take

                actual_sold = quantity - remaining_to_sell
                if actual_sold > 0:
                    # Selling price: cost + 10–30 % margin
                    avg_cost = total_cost / actual_sold
                    margin = Decimal(str(random.uniform(1.10, 1.30)))
                    selling_price = (avg_cost * margin).quantize(Decimal('0.01'))

                    SaleItem.objects.create(
                        sale=sale,
                        product=product,
                        quantity=actual_sold,
                        price=selling_price,
                    )

                    # Subtotal uses the selling price (revenue), not cost
                    subtotal += selling_price * actual_sold

            # Finalise totals
            discount = min(sale.discount, subtotal)
            sale.subtotal = subtotal
            sale.discount = discount
            sale.total = subtotal - discount
            sale.save(update_fields=['subtotal', 'discount', 'total'])

            # Create payment record(s)
            if payment_status != Sale.PaymentStatus.PENDING and sale.total > 0:
                if payment_status == Sale.PaymentStatus.FULL:
                    amount_paid = sale.total
                else:
                    amount_paid = (
                        sale.total * Decimal(str(random.uniform(0.4, 0.8)))
                    ).quantize(Decimal('0.01'))

                SalePayment.objects.create(
                    sale=sale,
                    payment_date=sale_date,
                    amount_paid=amount_paid,
                    payment_method=random.choice(payment_methods),
                )

            # Recalculate stock quantities from ledger
            for product in selected_products:
                Ledger.recalculate_product_quantity(product)

            sales.append(sale)

        return sales

    def print_summary(self, products, suppliers, customers, inventories, purchases, sales):
        """Print summary of seeded data"""
        from django.db.models import Sum

        self.stdout.write('\n' + '=' * 60)
        self.stdout.write(self.style.SUCCESS('DATABASE SEEDING COMPLETED SUCCESSFULLY!'))
        self.stdout.write('=' * 60)

        self.stdout.write('\n📊 SUMMARY:')
        self.stdout.write(f'  • Products:     {len(products)}')
        self.stdout.write(f'  • Suppliers:    {len(suppliers)}')
        self.stdout.write(f'  • Customers:    {len(customers)}')
        self.stdout.write(f'  • Inventories:  {len(inventories)}')
        self.stdout.write(f'  • Purchases:    {len(purchases)}')
        self.stdout.write(f'  • Sales:        {len(sales)}')

        purchase_total = Purchase.objects.aggregate(Sum('total'))['total__sum'] or Decimal('0')
        sale_total     = Sale.objects.aggregate(Sum('total'))['total__sum'] or Decimal('0')
        ledger_count   = Ledger.objects.count()

        self.stdout.write(f'\n💰 FINANCIAL SUMMARY:')
        self.stdout.write(f'  • Total Purchases: Rs. {purchase_total:,.2f}')
        self.stdout.write(f'  • Total Sales:     Rs. {sale_total:,.2f}')
        self.stdout.write(f'  • Ledger Entries:  {ledger_count}')

        self.stdout.write(f'\n🔐 LOGIN CREDENTIALS:')
        self.stdout.write(f'  • Username: admin')
        self.stdout.write(f'  • Password: admin123')

        self.stdout.write('\n✅ You can now:')
        self.stdout.write('  1. Login to Django admin: http://localhost:8000/admin/')
        self.stdout.write('  2. Test API endpoints:    http://localhost:8000/api/dashboard/')
        self.stdout.write('  3. View your frontend dashboard with real data!')
        self.stdout.write('\n' + '=' * 60 + '\n')