@echo off
rem 备份：pg_dump 自定义格式 → data/backups/（blob 已在 data/blobs/，无需另拷）
rem 完整备份集 = 最新 dump + data/blobs/ 目录（DATA-MODEL §8）
cd /d "%~dp0.."
set TS=%date:~0,4%%date:~5,2%%date:~8,2%_%time:~0,2%%time:~3,2%
set TS=%TS: =0%
docker exec arw-postgres pg_dump -U arw -d arw -Fc -f /tmp/arw_backup.dump || (echo pg_dump 失败 & exit /b 1)
docker cp arw-postgres:/tmp/arw_backup.dump "data\backups\arw_%TS%.dump"
docker exec arw-postgres psql -U arw -d arw -c "SELECT pg_size_pretty(pg_database_size('arw'));" >nul
echo 备份完成: data\backups\arw_%TS%.dump
dir /b "data\backups"
