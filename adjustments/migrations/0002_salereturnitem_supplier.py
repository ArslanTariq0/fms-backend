import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('adjustments', '0001_initial'),
        ('supplier', '0003_rename_supplier_name_supplier_name_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='salereturnitem',
            name='supplier',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='sale_return_items',
                to='supplier.supplier',
                verbose_name='Supplier',
            ),
        ),
    ]