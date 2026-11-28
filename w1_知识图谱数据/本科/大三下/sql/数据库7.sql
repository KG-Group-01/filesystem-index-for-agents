select count(*) from flight_info;
truncate flight_info；
use oreo;
show index from flight_info;
select avg(Distance) from flight_info;

create index origin_index on flight_info(Origin);
drop index origin_index on flight_info;

#数据库8
#1. 查询出发地（Origin）为MDW的航班的平均到达延误（ArrTime,CRSArrTime），并记录查询时间。使用索引进行加速并记录查询时间。
select avg(ArrTime-CRSArrTime) from flight_time where Id in (select Id from flight_info where Origin='MDW');
#2. 查询出发地（Origin）为MDW并且到达地（Dest）为LAX的航班的平均到达延误（ArrTime,CRSArrTime），并记录查询时间。使用索引进行加速并记录查询时间。
#如何设置索引查询用时最短？
select avg(ArrTime-CRSArrTime) from flight_time where Id in (select Id from flight_info where Origin='MDW' and Dest='LAX');
create index origin_index on flight_info (Origin);
create index dest_index on flight_info (Dest);
#3.查询航线距离（Distance）大于1000的航班平均到达延误时间。并对比添加索引前后的查询时间。

#4.查询出发地带有“L”字母的航班平均到达延误时间。并对比添加索引前后的查询时间。
# 如果条件是“以L字母开头的出发地”，效果如何？

#5.查询出发地为MDW或者LAX的航班平均到达延误时间。并对比添加索引前后的查询时间。
