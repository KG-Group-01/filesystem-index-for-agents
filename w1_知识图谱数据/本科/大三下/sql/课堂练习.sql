use zhangsan_db;

select * from flight_info group by Origin;


show tables;

show create table flight_date;

# 1.查询 flight_date 表中总共有多少行数据？
select count(*) as 结果 from flight_date;

# 2.查询 flight_info 表中的有多少个不同的出发地（Origin）？（有多少个不重复的取值）
select count(distinct(Origin)) as `结果` from flight_info;

# 3.查询 flight_info 表中航线距离（Distance）的平均值是多少？
select avg(Distance) from flight_info;

# 4.计算 flight_time 表中出发延误（涉及DepTime和CRSDepTime）
select DepTime, CRSDepTime, DepTime - CRSDepTime as Delay from flight_time;

# 5. 计算 flight_time 表中到达延误（涉及ArrTime和CRSArrTime）的平均值
select avg(ArrTime-CRSArrTime) from flight_time;



# 1.查询 flight_date 表中3月（Month）的航班有多少？
select count(*) from flight_date where Month=3 ;

# 2.查询 flight_info 表中从明尼苏达（MDW）出发所有航班的编号（Id）和目的地（Dest）？
select Id, Dest from flight_info where Origin='MDW';

# 3.查询 flight_info 表中到达明尼苏达（MDW）的航班平均距离（Distance）？
select avg(Distance) from flight_info where Dest='MDW';

# 4.计算 flight_time 表中出发时间为9点~10点所有航班的平均到达延误（ ArrTime和CRSArrTime ）
select avg(ArrTime-CRSArrTime) from flight_time where DepTime between 900 and 1000;

# *5.查询 flight_info 表中所有从“带有字母M的机场”出发的航班，平均距离（Distance）为多少？
select Origin from flight_info where Origin like '%M%';



# 1.查询 flight_date 表中3月19日（Month Date）的航班有多少个？
select count(*) from flight_date where Month=3 and Day=19;


# 2.查询 flight_info 表中从MDW之外的机场出发 到达LAX的所有航班信息？
select * from flight_info where not Origin='MDW' and Dest='LAX';


# 3.查询 flight_info 表中目的地为 MDW、LAX或LAS 的航班平均距离（Distance）？
select avg(Distance) from flight_info where Dest='MDW' or Dest='LAX' or Dest='LAX';

select avg(Distance) from flight_info where Dest in ('MDW','LAX','LAX');

# 4.查询 flight_info 表中目的地为 MDW、LAX或LAS，并且航线距离大于100的航班，距离的平均值，最小值，最大值
select avg(Distance), min(Distance), max(Distance) from flight_info where Dest in ('MDW','LAX','LAX') and Distance>100;

select avg(Distance) from flight_info where (Dest='MDW' or Dest='LAX' or Dest='LAX') and Distance>100;

# 1.查询 flight_date 表中每个月（Month）分别的航班个数？
select `Month`, count(*) from flight_date group by `Month`;

# 2.查询 flight_date 表中周五、周六、周日分别的航班个数？
select * from flight_date;
select Weekday, count(*) from flight_date group by Weekday having Weekday in (5,6,7);

# 3.以列表形式展示： flight_info 表中每个到达机场（Dest）对应的所有出发机场（Origin）、最短航线距离、最大航线距离
select Dest, group_concat(Origin), min(Distance), max(Distance) from flight_info group by Dest;

# 4.查询 flight_info 表中每个到达机场（Dest）相关的航班中最短、最长的航班距离？
select Dest, min(Distance), max(Distance) from flight_info group by Dest;

# 5.查询 flight_info 表中每个到达机场（Dest）相关的航班中最短、最长的航班距离，并对机场附加一个筛选条件：相关航班平均距离不小于100
select Dest, min(Distance), max(Distance) from flight_info group by Dest having min(Distance)>=100;

# 1.查询flight_date表的第51~60行；
select * from flight_date limit 10 offset 50;

# 2.查询flight_date表中2008年1~3月中周日的航班数量
select count(*) from flight_date where `Year`=2008 and `Month` in (1,2,3) and `Weekday`=7;


# 3.查询flight_info表中航班记录数量最多的10个出发机场，
# 按照航班记录数量从大到小的顺序汇报这些机场的标识和相应的航班记录数量
select Origin, count(*) from flight_info 
group by Origin order by count(*) desc limit 10;

# 4.查询flight_info表到达OAK机场，航线距离在100~500范围内，并且以字母’L’开头的出发机场，并去重
select distinct(Origin) from flight_info where Dest='OAK' and (Distance between 100 and 500)
and Origin like 'L%';

# 5.查询flight_info表中航班记录数量大于50的到达机场，汇报这些机场和相应的最大航线距离，
# 结果按最大航线距离从大到小的顺序排列
select Dest, max(Distance) from flight_info
group by Dest
having count(*) > 50
order by max(Distance) desc;

# 1.计算3月（Month）出发的航班平均距离（Distance）是多少？
select avg(Distance) from flight_info where Id in
(select Id from flight_date where `Month`=3) ;

# 2.统计从LAS出发（Origin）、并且计划出发时间（CRSDepTime）在9点~11点的航班有多少个？
select count(*) from flight_time where (CRSDepTime between 900 and 1100) and
Id in 
(select Id from flight_info where Origin='LAX');


# 3.查询从LAS出发、计划出发时间在9点~11点的航班都是在哪些月份？
select `Month` from flight_date where 
Id in (select Id from flight_time where (CRSDepTime between 900 and 1100))
and
Id in (select Id from flight_info where Origin='LAS');


select `Month` from flight_date where 
Id in 
  (select Id from flight_time where (CRSDepTime between 900 and 1100) and 
     Id in (select Id from flight_info where Origin='LAS'));


# 这些航班的平均距离是多少？
select avg(Distance) from flight_info where Id in
(select Id from flight_date where `Month` in (4,9,10,10)) ;

select avg(Distance) from flight_info where Id in
(select Id from flight_date where `Month` in (
select `Month` from flight_date where 
Id in 
  (select Id from flight_time where (CRSDepTime between 900 and 1100) and 
     Id in (select Id from flight_info where Origin='LAS'));
     )) 

# 4.计算从LAS出发，到达（DepTime、CRSDepTime）延误时间超过20的航班的平均距离？
select avg(Distance) from flight_info where Origin='LAS' and Id in 
(select Id from flight_time where DepTime-CRSDepTime>20);

# 5.计算从LAS出发，经过一站中转，然后到达LAX的航班组合有多少？不重复的航班组合有多少？

LAS ->  ??? ->  LAX

LAS ->  A  ( flight_info 1: Origin = LAS, Dest ?
B -> LAX ( flight_info 2: Dest = LAX, Origin ?
A=B

select count(distinct(Dest)) from flight_info where Origin='LAS' and Dest in 
(select Origin from flight_info where Dest='LAX');


(LAS, ???, LAX)


# 1.对航线距离（Distance）小于平均水平的航班，平均出发延误（DepTime, CRSDepTime）时间为多少？
# 对大于平均水平的航班，延误时间是多少？

select avg(DepTime-CRSDepTime) from flight_time where Id in
(select Id from flight_info 
where Distance >= (select avg(Distance) from flight_info));


# 2.查询：在4月的周末出发，并且出发机场的累计航班记录大于100条，
# 满足这样要求的目的地机场有哪些？
select Dest from flight_info where 
Origin in 
(select Origin from flight_info group by Origin having count(*)>100)
and Id in
(select Id from flight_date where `Month`=4 and `Weekday` in (6,7));


# 3.查询：小明整理了一份航班列表，这些航班都是从带有L字母的机场出发、到达带有S字母的机场；
# 请参考这份列表，查询航线距离比列表中任何一个都更大的航班，计算相应的平均到达延误时间。

select avg(ArrTime-CRSArrTime) from flight_time where Id
in
(select Id from flight_info where
Distance >
all(select Distance from flight_info where Origin like '%L%' and Dest like '%S%'));

#  1.计算3月（Month）出发的航班平均距离（Distance）是多少？

# 嵌套查询
select avg(Distance) from flight_info where Id in 
(select Id from flight_date where Month = 3);

# inner join
select avg(Distance) from flight_info as fi inner join flight_date as fd 
on fi.Id = fd.Id where `Month`=3;

# 2.统计从LAS出发（Origin）、并且计划出发时间（CRSDepTime）在9点~11点的航班有多少个？
# 嵌套查询
select count(*) from flight_time where CRSDepTime between 900 and 1100 
and Id in (select Id from flight_info where Origin = 'LAS');

select count(*) from
flight_info as fi inner join flight_time as ft
on fi.Id = ft.Id
where Origin='LAS' and CRSDepTime between 900 and 1100;


# 3.查询从LAS出发、计划出发时间在9点~11点的航班都是在哪些月份？
# 这些航班的平均距离是多少？
# 嵌套查询 
select `Month` from flight_date where Id in
(select Id from flight_time where CRSDepTime between 900 and 1100 
and Id in (select Id from flight_info where Origin = 'LAS'));


select avg(Distance) from flight_time ft inner join flight_date fd inner join flight_info fi
on ft.Id = fd.Id and fd.Id = fi.Id
where CRSDepTime between 900 and 1100 
and   Origin = 'LAS'
and  `Month` in (4,9,10);



# 4.计算从LAS出发，到达（DepTime、CRSDepTime）延误时间超过20的航班的平均距离？
# 嵌套查询  
select avg(Distance) from flight_info where Origin='LAS' and Id in
(select Id from flight_time where DepTime-CRSDepTime>20);

select avg(Distance) from
flight_info as fi inner join flight_time as ft
on fi.Id = ft.Id
where DepTime-CRSDepTime>20
and Origin='LAS';

# 5.计算从LAS出发，经过一站中转，然后到达LAX的航班组合有多少？
# 和嵌套查询的结果是否有差别？

select count(distinct(Origin)) from flight_info where Dest='LAX' and Origin in
(select Dest from flight_info where Origin='LAS');
# 10 - 去重
# 28

select count(distinct(f1.Dest)) from
flight_info as f1 inner join flight_info as f2
on f1.Dest = f2.Origin
where f2.Dest='LAX' and f1.Origin='LAS';
# 10 - 去重
# 83

show tables;
CREATE TABLE flight_info_small AS SELECT * FROM flight_info limit 500

# avg(DepTime-CRSDepTime)
select avg(DepTime-CRSDepTime) from flight_time as ft left outer join flight_info_small as fis
on ft.Id = fis.Id where DepTime between 1900 and 2200 and Distance > 500
# 0.2327 -4.3050
# 26.4805 35.5714  - where 时间
# 44 - 44

# 2.将 flight_time 和 filight_info_small 表进行右连接，
# 然后和 flight_date 表进行左连接，然后查询平均到达延误（ArrTime、CRSArrTime）？
(ft right fis) left fd

select * from
flight_time as ft right outer join flight_info_small as fis on ft.Id=fis.Id
left outer join flight_date as fd on fis.Id=fd.Id where fis.Origin='LAX' and fd.Month=3
and ft.DepTime>900

出发机场为 LAX、并且出发的月份是3月、并且出发时间在9点之后

# 将时间划分为4个时间段（0~8 早上、8~12 上午、12~16 下午、16~24晚上），展示前10行结果；
select *,
case when DepTime<=800 then '早上'
when DepTime<=1200 then '上午'
when DepTime<=1800 then '下午'
else '晚上'
end as `时间段`
from flight_time limit 10;

# 统计各个时间段中的平均到达延误时间（ArrTime、CRSArrTime）
select avg(ArrTime-CRSArrTime), `时间段`
from
(select *,
case when DepTime<=800 then '早上'
when DepTime<=1200 then '上午'
when DepTime<=1800 then '下午'
else '晚上'
end as `时间段`
from flight_time) as new_table group by `时间段`

# 统计各个时间段中航班的平均航线距离（Distance）
select avg(Distance), `时间段` from
(select *,
case when DepTime<=800 then '早上'
when DepTime<=1200 then '上午'
when DepTime<=1800 then '下午'
else '晚上'
end as `时间段`
from flight_time) as new_table left outer join flight_info as fi
on fi.Id = new_table.Id group by `时间段`

# 统计3月份“下午”时段出发的航班的平均到达延误
select avg(ArrTime-CRSArrTime), `时间段` from
(select *,
case when DepTime<=800 then '早上'
when DepTime<=1200 then '上午'
when DepTime<=1800 then '下午'
else '晚上'
end as `时间段`
from flight_time) as new_table left outer join flight_date as fd
on fd.Id = new_table.Id where `Month`=3 and `时间段`='下午'

select avg(ArrTime-CRSArrTime),
case when DepTime<=800 then '早上'
when DepTime<=1200 then '上午'
when DepTime<=1800 then '下午'
else '晚上'
end as `时间段` from flight_time as ft left join flight_date as fd
on ft.Id = fd.Id where `Month`=3 and `时间段`='下午'


# “晚上”出发的航班数量是“上午”出发的航班数量的多少倍？
select 
sum(case when DepTime between 1800 and 2400 then 1 else 0 end)
/
sum(case when DepTime between 800 and 1200 then 1 else 0 end) as ABC
from flight_time



show tables;

create table flight_result (
`Id` INT NOT NULL,
`ArrDelay` INT,
`DepDelay` INT,
`Origin` varchar(10),
`Dest` varchar(10),
primary key(`Id`));

# 1.用insert命令添加一行数据 (101, 72, 19, ‘MDW’, ‘LAS’) 到刚刚建立的 flight_result 表，并用select检查是否插入成功。
#用 insert into values 和 insert into set 分别进行实验
#重复执行1中的insert命令，是否执行成功？为什么？

insert into flight_result #(Id, ArrDelay, DepDelay, Origin, Dest) 
values (101, 72, 19, 'MDW', 'LAS');

select * from flight_result;

# 2.从 flight_info 表中提取航线距离Distance最大的5条记录，
# 将[ID、Origin、Dest]信息添加到新建立的 flight_result 表；
insert into flight_result (Id, Origin, Dest)
select Id, Origin, Dest from flight_info order by Distance desc limit 5

select * from flight_result;

# 3.从 flight_info 表和 flight_time 中联合提取：航线距离Distance最大的5条记录，
# 将[ID、到达延误、出发延误、Origin、Dest]完整信息添加到新建立的 flight_result 表；
# 应该用表连接还是嵌套查询？为什么？
# 注意使用表的重命名来简化命令、避免字段重复或者歧义

truncate flight_result;

insert into flight_result 
select ft.Id, ArrTime-CRSArrTime, DepTime-CRSDepTime, Origin, Dest 
from flight_info as fi left join flight_time as ft 
on fi.Id = ft.Id order by Distance desc limit 5;


drop table mytest;
CREATE TABLE mytest AS SELECT * FROM flight_info limit 20; 
ALTER TABLE mytest ADD PRIMARY KEY (Id) ;
select * from mytest order by Distance desc;

# 1.对 mytest 表中 Id 在 10000~20000 范围内的数据行，
# 将 Origin 字段的值标记为 “TARGET”进行更新
update mytest set Origin='TARGET' where Id between 10000 and 20000;
select * from mytest order by Distance desc;

# 2.对 mytest 表中 Id 小于 10000 的数据行，将 Origin 字段的值标记为 “TARGET-O”，
# 将 Dest 字段标记为“TARGET-D”

update mytest set Origin='TARGET-O', Dest='TARGET-D' where Id < 10000;
select * from mytest order by Distance desc;

# 3.对 mytest 表中 Id 小于 10000 的数据行，将 Distance 字段的值都增加10000。
update mytest set Distance = Distance + 10000 where Id < 10000;
select * from mytest order by Distance desc;

# 4.
delete from mytest where Id > 40000;
select * from mytest order by Distance desc;


use zhangsan_db;
drop table mytest;
CREATE TABLE mytest AS SELECT * FROM flight_info limit 20; 
ALTER TABLE mytest ADD PRIMARY KEY (Id) ;
select * from mytest order by Distance desc;

update mytest set Dest='TARGET' where Origin like '%L%';

update mytest set Dest='TARGET' where Id in (select Id from flight_info where Origin like '%L%');


update mytest set Dest='TARGET' where Id in (select Id from mytest where Origin like '%L%')  


# 1.对 mytest 表中航线距离Distance大于1500，并且出发机场或者到达机场标识含有字母“L”的数据行，将 UniqueCarrier 字段的值标记为 “TARGET” 。
update mytest set UniqueCarrier='TARGET'
where Distance > 1500 and (Origin like '%L%' or Dest like '%L%');
select * from mytest order by Distance desc;


#2. 在任务1的基础上进行更新：若 Distance的值大于1000，则将UniqueCarrier 字段的值标记为 “TARGET-P”,否则标记为“TARGET-N”。
update mytest set UniqueCarrier= if( Distance>1000,  'TARGET-P', 'TARGET-N');
select * from mytest order by Distance desc;


# 3.对 mytest 表，将航线距离Distance从原本的连续数值更新为3个水平的离散变量：
# 水平0表示航线距离在0~1000，1表示在1000~2000范围，2表示航线距离大于2000.
update mytest set UniqueCarrier= 
case
when Distance<=1000 then 0
when Distance<=2000 then 1
else 2
end
where Origin like '%A%';

select * from mytest order by Distance desc;

# 对 mytest 表，删除航线距离Distance最大的3行记录。
delete from mytest order by Distance desc limit 3;

select Id from flight_info order by Distance limit 3

# 对 mytest 表，删除出发地或目的地机场为“MDW”并且在3月份出发的航班记录。
delete from mytest where Id in (
select fi.Id from flight_info fi inner join flight_date fd on fi.Id=fd.Id where (Origin='MDW' or Dest='MDW') and `Month`=3
);

select fi.Id from mytest fi inner join flight_date fd on fi.Id=fd.Id where (Origin='MDW' or Dest='MDW') and `Month`=3;

delete from mytest where Id in (...);


select count(*) from flight_info;
select * from flight_info;

truncate flight_info;

show index from flight_info;
drop index origin_index on flight_info;

select avg(Distance) from flight_info where Origin='MDW';

create index origin_index on flight_info (Origin);

select avg(ArrTime-CRSArrTime) from flight_time where Id in ( select Id from flight_info where Origin='LAS' );


# 方案1
select avg(ArrTime-CRSArrTime) from flight_time where Id in (
select Id from flight_info where Origin='MDW' and Dest = 'LAX'
);

create index origin_index on flight_info (Origin);
create index dest_index on flight_info (Dest);

# 0.5

# 方案2
create index origin_dest_index on flight_info (Origin,Dest);

use zhangsan_db;
truncate flight_time;
truncate flight_date;

select count(*) from flight_time;
select count(*) from flight_date;
select count(*) from flight_info;


show index from flight_info;

select count(*) from flight_info where Origin='LAS';


select avg(DepTime-CRSDepTime), min(DepTime-CRSDepTime),   
max(DepTime-CRSDepTime) from flight_time where Id in 
(select Id from flight_info where Origin = 'ABE' and Cancelled=0)

