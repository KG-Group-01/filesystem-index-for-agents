#使用数据库
use test;
show tables;
select * from flight_info;
select * from flight_date;
select * from flight_time;
#查看某个表的具体字段名称
show create table flight_date;
#去除查询结果的重复值:使用select distinct xx 或select distinct （xx） 
select distinct Origin from flight_info;
#用AS给列设置别名(AS也可以省略)
select Origin AS 出发地, Dest AS 目的地 from flight_info；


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

#select-from-where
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

#not、and和or的用法（not用在限定条件之前）
# 1.查询 flight_date 表中3月19日（Month Date）的航班有多少个？
select count(*) from flight_date where Month=3 and Day=19;

# 2.查询 flight_info 表中从MDW之外的机场出发到达LAX的所有航班信息？
select * from flight_info where not Origin='MDW' and Dest='LAX';

# 3.查询 flight_info 表中目的地为 MDW、LAX或LAS 的航班平均距离（Distance）？
select avg(Distance) from flight_info where Dest='MDW' or Dest='LAX' or Dest='LAX';

select avg(Distance) from flight_info where Dest in ('MDW','LAX','LAX');

# 4.查询 flight_info 表中目的地为 MDW、LAX或LAS，并且航线距离大于100的航班，距离的平均值，最小值，最大值
select avg(Distance), min(Distance), max(Distance) from flight_info where Dest in ('MDW','LAX','LAX') and Distance>100;

select avg(Distance) from flight_info where (Dest='MDW' or Dest='LAX' or Dest='LAX') and Distance>100;

#group by对查询结果分组
#单独使用 GROUP BY 关键字时，查询结果会只显示每个分组的第一条记录；GROUP_CONCAT() 函数会把每个分组的字段值都显示出来
#WITH ROLLUP () 该语句家在group by 之后，将会在所有记录的最后加上一条记录，这条记录是上面所有记录的“合计”
#having常与group by搭配使用，指定了针对组的搜索条件

#select-where-groupby-having
# 1.查询 flight_date 表中每个月（Month）分别的航班个数？
select Month, count(*) from flight_date group by Month;

# 2.查询 flight_date 表中周五、周六、周日分别的航班个数？
select * from flight_date;
select Weekday, count(*) from flight_date group by Weekday having Weekday in (5,6,7);

# 3.以列表形式展示： flight_info 表中每个到达机场（Dest）对应的所有出发机场（Origin）、最短航线距离、最大航线距离
select Dest, group_concat(Origin), min(Distance), max(Distance) from flight_info group by Dest;

# 4.查询 flight_info 表中每个到达机场（Dest）相关的航班中最短、最长的航班距离？
select Dest, min(Distance), max(Distance) from flight_info group by Dest;

# 5.查询 flight_info 表中每个到达机场（Dest）相关的航班中最短、最长的航班距离，并对机场附加一个筛选条件：相关航班平均距离不小于100
select Dest, min(Distance), max(Distance) from flight_info group by Dest having min(Distance)>=100;


#limit和offset限制结果的数量，LIMIT 10 OFFSET 5表示从第五行开始返回连续的十行（6-15）；workbench里默认limit1000

#order by指结果按order by后的目标排序，可有多个目标，按顺序排，asc升序，desc降序
#综合练习***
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
and Origin like '%L%';

# 5.查询flight_info表中航班记录数量大于50的到达机场，汇报这些机场和相应的最大航线距离，结果按最大航线距离从大到小的顺序排列
select Dest, max(Distance) from flight_info
group by Dest
having count(*) > 50
order by max(Distance) desc;