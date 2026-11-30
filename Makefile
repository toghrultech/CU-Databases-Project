N ?= 100000
SQL = docker compose exec -T db mariadb shop

up:    ## start MariaDB with the binlog settings FLASHBACK needs
	docker compose up -d --wait

seed:  ## load N customers and their accounts, orders and items
	(echo "SET @n = $(N);"; cat sql/seed.sql) | $(SQL)

down:  ## stop MariaDB and delete its data
	docker compose down -v
