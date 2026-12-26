from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('datasets', '0002_dataset_source_url')]

    operations = [
        migrations.CreateModel(
            name='StoredFile',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=300, unique=True)),
                ('digest', models.CharField(max_length=64)),
                ('data', models.BinaryField()),
            ],
        ),
    ]
