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

        # Clear data if requested
        if options['clear']:
            self.stdout.write(self.style.WARNING('Clearing existing data...'))
            self.clear_data()
            self.stdout.write(self.style.SUCCESS('✓ Data cleared'))

        try:
            with transaction.atomic():
                # Create data in order of dependencies
                self.stdout.write('\nCreating base data...')

                # 1. Create superuser if doesn't exist
                user = self.create_superuser()

                # 2. Create Products
                products = self.create_products()
                self.stdout.write(self.style.SUCCESS(f'✓ Created {len(products)} products'))

                # 3. Create Suppliers
                suppliers = self.create_suppliers(count)
                self.stdout.write(self.style.SUCCESS(f'✓ Created {len(suppliers)} suppliers'))

                # 4. Create Customers
                customers = self.create_customers(count)
                self.stdout.write(self.style.SUCCESS(f'✓ Created {len(customers)} customers'))

                # 5. Create Inventories
                inventories = self.create_inventories()
                self.stdout.write(self.style.SUCCESS(f'✓ Created {len(inventories)} inventories'))

                # 6. Create Purchases with Items (builds inventory via FIFO)
                self.stdout.write('\nGenerating purchase transactions...')
                purchases = self.create_purchases(
                    suppliers,
                    inventories,
                    products,
                    count,
                    days_back
                )
                self.stdout.write(self.style.SUCCESS(f'✓ Created {len(purchases)} purchases'))

                # 7. Create Sales with Items (consumes inventory via FIFO)
                self.stdout.write('\nGenerating sales transactions...')
                sales = self.create_sales(
                    customers,
                    inventories,
                    products,
                    count * 2,  # More sales than purchases
                    days_back
                )
                self.stdout.write(self.style.SUCCESS(f'✓ Created {len(sales)} sales'))

                # Summary
                self.print_summary(products, suppliers, customers, inventories, purchases, sales)

        except Exception as e:
            self.stdout.write(self.style.ERROR(f'\n✗ Error: {str(e)}'))
            raise CommandError(f'Seeding failed: {str(e)}')

    def clear_data(self):
        """Clear existing data"""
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
        """Create products for each category"""
        products_data = [
            # Fertilizers
            ('NPK Fertilizer 20-20-20', Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.KG, 450.00),
            ('Urea Fertilizer', Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.FORTYKG, 2800.00),
            ('DAP (Diammonium Phosphate)', Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.FORTYKG,
             3200.00),
            ('Potash Fertilizer', Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.KG, 380.00),
            ('Calcium Nitrate', Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.KG, 420.00),
            ('Ammonium Sulfate', Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.FORTYKG, 2600.00),
            ('Muriate of Potash (MOP)', Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.KG, 360.00),
            ('Single Super Phosphate (SSP)', Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.FORTYKG,
             2400.00),
            ('Compost Fertilizer', Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.BAG, 180.00),
            ('Micronutrient Mix', Product.CategoryChoices.FERTILIZER, Product.UnitOfMeasureChoices.KG, 890.00),

            # Medicines/Pesticides
            ('Glyphosate Herbicide', Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.LITER, 1200.00),
            ('Imidacloprid Insecticide', Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.BOTTLE, 850.00),
            ('Mancozeb Fungicide', Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.KG, 920.00),
            ('Cypermethrin Insecticide', Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.LITER, 1100.00),
            ('2,4-D Herbicide', Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.LITER, 980.00),
            ('Chlorpyrifos Insecticide', Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.LITER, 1050.00),
            ('Sulfur Fungicide', Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.KG, 680.00),
            ('Deltamethrin Spray', Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.BOTTLE, 780.00),
            ('Copper Oxychloride', Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.KG, 720.00),
            ('Carbendazim Fungicide', Product.CategoryChoices.MEDICINE, Product.UnitOfMeasureChoices.LITER, 1150.00),

            # Seeds
            ('Wheat Seeds - Premium', Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.KG, 95.00),
            ('Corn Seeds - Hybrid', Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.KG, 320.00),
            ('Rice Seeds - Basmati', Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.KG, 180.00),
            ('Cotton Seeds - BT', Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.PACKET, 450.00),
            ('Sunflower Seeds', Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.KG, 240.00),
            ('Tomato Seeds - Hybrid', Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.PACKET, 280.00),
            ('Chili Seeds', Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.PACKET, 220.00),
            ('Cucumber Seeds', Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.PACKET, 190.00),
            ('Onion Seeds', Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.PACKET, 210.00),
            ('Spinach Seeds', Product.CategoryChoices.SEEDS, Product.UnitOfMeasureChoices.PACKET, 160.00),
        ]

        products = []
        for name, category, unit, price in products_data:
            product, created = Product.objects.get_or_create(
                product_name=name,
                defaults={
                    'product_category': category,
                    'unit_of_measure': unit,
                    'product_price': Decimal(str(price)),
                    'is_active': True,
                    'quantity': 0  # Will be updated by ledger entries
                }
            )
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
        for i, name in enumerate(supplier_names[:count]):
            supplier, created = Supplier.objects.get_or_create(
                name=name,
                defaults={
                    'phone': f'0{random.randint(300, 349)}-{random.randint(1000000, 9999999)}',
                    'email': f'{name.lower().replace(" ", ".")}@company.com',
                    'address': f'{random.randint(1, 999)} Industrial Area, {random.choice(cities)}, Pakistan',
                    'is_active': True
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
        for i in range(count):
            first = random.choice(first_names)
            last = random.choice(last_names)
            business = random.choice(business_types)
            name = f'{first} {last} {business}'

            customer, created = Customer.objects.get_or_create(
                name=name,
                defaults={
                    'phone': f'0{random.randint(300, 349)}-{random.randint(1000000, 9999999)}',
                    'address': f'Village {random.choice(["Kot", "Chak", "Mauza"])} {random.randint(1, 99)}, {random.choice(cities)}, Punjab',
                    'current_balance': '0.00',
                    'is_active': True
                }
            )
            customers.append(customer)

        return customers

    def create_inventories(self):
        """Create inventory locations"""
        inventories_data = [
            ('Main Warehouse Gujranwala', 'GT Road, Industrial Area, Gujranwala', 'Primary storage facility'),
            ('Sialkot Branch', 'Daska Road, Sialkot', 'Branch warehouse for Sialkot region'),
            ('Gujrat Depot', 'Main Bazar, Gujrat', 'Distribution point for Gujrat district'),
        ]

        inventories = []
        for name, location, description in inventories_data:
            inventory, created = Inventory.objects.get_or_create(
                inventory_name=name,
                defaults={
                    'location': location,
                    'description': description
                }
            )
            inventories.append(inventory)

        return inventories

    def create_purchases(self, suppliers, inventories, products, count, days_back):
        """Create purchase orders with FIFO ledger entries"""
        purchases = []
        today = timezone.now().date()

        for i in range(count):
            # Random date in the past
            days_ago = random.randint(0, days_back)
            purchase_date = today - timedelta(days=days_ago)

            # Select random supplier and inventory
            supplier = random.choice(suppliers)
            inventory = random.choice(inventories)

            # Determine payment status (80% full, 15% partial, 5% pending)
            rand = random.random()
            if rand < 0.80:
                payment_status = Purchase.PaymentStatus.FULL
            elif rand < 0.95:
                payment_status = Purchase.PaymentStatus.PARTIAL
            else:
                payment_status = Purchase.PaymentStatus.PENDING

            payment_method = random.choice([
                Purchase.PaymentMethod.CASH,
                Purchase.PaymentMethod.CHEQUE,
                Purchase.PaymentMethod.ONLINE_APP
            ])

            # Create purchase
            purchase = Purchase.objects.create(
                supplier=supplier,
                inventory=inventory,
                purchase_date=purchase_date,
                payment_method=payment_method,
                payment_status=payment_status,
                discount=Decimal(str(random.randint(0, 5000)))
            )

            # Add 2-5 items to purchase
            num_items = random.randint(2, 5)
            selected_products = random.sample(products, num_items)

            subtotal = Decimal('0')
            for product in selected_products:
                quantity = random.randint(10, 100)

                # Price with slight variation from product price
                price_variation = random.uniform(0.95, 1.05)
                price = product.product_price * Decimal(str(price_variation))
                price = price.quantize(Decimal('0.01'))

                # Create purchase item
                PurchaseItem.objects.create(
                    purchase=purchase,
                    product=product,
                    quantity=quantity,
                    price=price
                )

                # Create ledger entry (PURCHASE - adds to inventory)
                Ledger.objects.create(
                    inventory=inventory,
                    product=product,
                    purchase=purchase,
                    quantity=quantity,  # Positive for purchase
                    unit_price=price,
                    total_price=quantity * price,
                    remaining_quantity=quantity  # FIFO: starts with full quantity
                )

                subtotal += quantity * price

            # Update purchase totals
            purchase.subtotal = subtotal
            purchase.total = subtotal - purchase.discount
            purchase.save(update_fields=['subtotal', 'total'])

            # Create payment if not PENDING
            if payment_status != Purchase.PaymentStatus.PENDING:
                if payment_status == Purchase.PaymentStatus.FULL:
                    amount_paid = purchase.total
                else:  # PARTIAL
                    amount_paid = purchase.total * Decimal(str(random.uniform(0.3, 0.7)))
                    amount_paid = amount_paid.quantize(Decimal('0.01'))

                PurchasePayment.objects.create(
                    purchase=purchase,
                    payment_date=purchase_date,
                    amount_paid=amount_paid,
                    remaining_amount=purchase.total - amount_paid,
                    payment_status=payment_status,
                    payment_method=payment_method
                )

            purchases.append(purchase)

        return purchases

    def create_sales(self, customers, inventories, products, count, days_back):
        """Create sales with FIFO consumption"""
        sales = []
        today = timezone.now().date()

        # Start sales after some purchases have been made
        min_days_ago = min(30, days_back - 10)

        for i in range(count):
            # Random recent date
            days_ago = random.randint(0, min_days_ago)
            sale_date = today - timedelta(days=days_ago)

            # Select random customer and inventory
            customer = random.choice(customers)
            inventory = random.choice(inventories)

            # Determine payment status (70% full, 20% partial, 10% pending)
            rand = random.random()
            if rand < 0.70:
                payment_status = Sale.PaymentStatus.FULL
            elif rand < 0.90:
                payment_status = Sale.PaymentStatus.PARTIAL
            else:
                payment_status = Sale.PaymentStatus.PENDING

            payment_method = random.choice([
                Sale.PaymentMethod.CASH,
                Sale.PaymentMethod.CHEQUE,
                Sale.PaymentMethod.ONLINE_APP
            ])

            # Create sale
            sale = Sale.objects.create(
                customer=customer,
                inventory=inventory,
                sale_date=sale_date,
                payment_method=payment_method,
                payment_status=payment_status,
                discount=Decimal(str(random.randint(0, 2000)))
            )

            # Add 1-4 items to sale
            num_items = random.randint(1, 4)
            selected_products = random.sample(products, num_items)

            subtotal = Decimal('0')
            for product in selected_products:
                # Check available stock in this inventory
                available = Ledger.objects.filter(
                    inventory=inventory,
                    product=product,
                    quantity__gt=0,  # Purchase entries
                    remaining_quantity__gt=0
                ).aggregate(total=models.Sum('remaining_quantity'))['total'] or 0

                if available <= 0:
                    continue  # Skip if no stock

                # Sell reasonable quantity (10-50% of available or max 20)
                max_qty = min(int(available * 0.5), 20)
                if max_qty < 1:
                    max_qty = min(available, 5)

                quantity = random.randint(1, max(1, max_qty))

                # FIFO Consumption
                remaining_to_sell = quantity
                total_cost = Decimal('0')

                # Get batches in FIFO order
                batches = Ledger.objects.filter(
                    inventory=inventory,
                    product=product,
                    quantity__gt=0,  # Purchase entries
                    remaining_quantity__gt=0
                ).order_by('id')  # FIFO

                for batch in batches:
                    if remaining_to_sell <= 0:
                        break

                    # Take from this batch
                    take = min(batch.remaining_quantity, remaining_to_sell)
                    batch.remaining_quantity -= take
                    batch.save(update_fields=['remaining_quantity'])

                    # Create sale ledger entry
                    Ledger.objects.create(
                        inventory=inventory,
                        product=product,
                        sale=sale,
                        quantity=-take,  # Negative for sale
                        unit_price=batch.unit_price,
                        total_price=take * batch.unit_price,
                        remaining_quantity=0
                    )

                    total_cost += take * batch.unit_price
                    remaining_to_sell -= take

                if quantity > remaining_to_sell:  # Some quantity was sold
                    actual_sold = quantity - remaining_to_sell
                    avg_price = total_cost / actual_sold if actual_sold > 0 else product.product_price

                    # Create sale item
                    SaleItem.objects.create(
                        sale=sale,
                        product=product,
                        quantity=actual_sold,
                        price=avg_price
                    )

                    subtotal += total_cost

            # Update sale totals
            sale.subtotal = subtotal
            sale.total = subtotal - sale.discount
            sale.save(update_fields=['subtotal', 'total'])

            # Create payment if not PENDING
            if payment_status != Sale.PaymentStatus.PENDING and sale.total > 0:
                if payment_status == Sale.PaymentStatus.FULL:
                    amount_paid = sale.total
                else:  # PARTIAL
                    amount_paid = sale.total * Decimal(str(random.uniform(0.4, 0.8)))
                    amount_paid = amount_paid.quantize(Decimal('0.01'))

                SalePayment.objects.create(
                    sale=sale,
                    payment_date=sale_date,
                    amount_paid=amount_paid,
                    remaining_amount=sale.total - amount_paid,
                    payment_status=payment_status,
                    payment_method=payment_method
                )

            sales.append(sale)

        return sales

    def print_summary(self, products, suppliers, customers, inventories, purchases, sales):
        """Print summary of seeded data"""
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

        # Calculate totals
        from django.db.models import Sum
        purchase_total = Purchase.objects.aggregate(Sum('total'))['total__sum'] or Decimal('0')
        sale_total = Sale.objects.aggregate(Sum('total'))['total__sum'] or Decimal('0')
        ledger_count = Ledger.objects.count()

        self.stdout.write(f'\n💰 FINANCIAL SUMMARY:')
        self.stdout.write(f'  • Total Purchases: Rs. {purchase_total:,.2f}')
        self.stdout.write(f'  • Total Sales:     Rs. {sale_total:,.2f}')
        self.stdout.write(f'  • Ledger Entries:  {ledger_count}')

        self.stdout.write(f'\n🔐 LOGIN CREDENTIALS:')
        self.stdout.write(f'  • Username: admin')
        self.stdout.write(f'  • Password: admin123')

        self.stdout.write('\n✅ You can now:')
        self.stdout.write('  1. Login to Django admin: http://localhost:8000/admin/')
        self.stdout.write('  2. Test API endpoints: http://localhost:8000/api/dashboard/')
        self.stdout.write('  3. View your frontend dashboard with real data!')
        self.stdout.write('\n' + '=' * 60 + '\n')