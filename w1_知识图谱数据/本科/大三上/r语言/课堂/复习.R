rm(list=ls())

exp(1000)
####判断语句
movie$type[movie$name=="美人鱼"]=="喜剧"
movie$name[movie$type=="喜剧"&movie$doubanscore>7]
##逻辑语句加减
(1!=2)+(3>4)
####输出向量
rr=c("男","女")
####判断类型
class(rr)
gender=as.factor(rr)
class(gender)

##安装包
install.packages("MASS")
##使用包
library(MASS)
require(MASS)
##自助法
help()
demo()#找例子

###数据类型
(class=factor(c("Poor","Improved","Excellent"),ordered = T))##有序型因子
(class=factor(c("poor","Improved","Excellent"),ordered = T,levels = c("poor","Improved","Excellent")))
as.character()##数据类型转换
is.character()##数据类型判断
class()##数据类型输出
##时间类数据
head(movie$showtime)
class(movie$showtime)
movie$showtime=as.Date(movie$showtime)
head(movie$showtime)
class(movie$showtime)
##改变时间数据形式
as.POSIXct("2015-11-27 01:30:00")
as.POSIXct("November-27-2015 01:30:00",format="%B-%d-%Y %H:%M:%S")
as.POSIXct("November-27-2015 01:30:00",format="%B-%d-%Y %H:%M:%S",tz="GMT")
format(movie$showtime,format="%m-%d-%Y")
Sys.time()##输出系统时间
##lubridate包
library(lubridate)
x=c(20090101,"2009-01-02")
ymd(x)
mday(x[2])
wday(x[2])
wday(x[2],label = T)
hour(as.POSIXct("2015-11-20 01:30:00"))
minute(as.POSIXct("2015-11-20 01:30:00"))
second(as.POSIXct("2015-11-20 01:30:00"))
##求两个日期距离的天数
begin=as.Date("2016-03-04")
end=as.Date("2016-05-08")
(during=end-begin)
difftime(end,begin,units = "weeks")#距离周数
##数据排序
head(movie[order(movie$showtime),c("name","showtime")])


###数据结构
##向量
#1.向量生成
c(1,2,3,4)
c("a","b")
seq(0,10,by=2)
1:10
set.seed(1234)
sample(1:10,5)#sample(被抽取的数据集合，抽取数量)
paste0("x_",1:5)#连接
#2.向量引用
x=c(1,2,3,4,5)
x[1]
#3.向量位置
which(x==3)#3在向量x的哪个位置
which.max(x)
which.min(x)
#4.向量计算
intersect(c(1,2,12),c(1,5,6))#交集
union(c(1,2,12),c(1,5,6))#并集
setdiff(c(1,2,12),c(1,5,6))#类似补集
#5.向量常用函数
x=c(1,3,7,10)
length(x)#向量长度
max(x)
min(x)
mean(x)
median(x)
quantile(x)
range(x)
#sort和order的区别
set.seed(1234)
(y=sample(20,5))  
sort(y)
sort(y,decreasing = T)
order(y)
y[order(y)]
#rank和order
rank(y)#原始向量排序之后的位置，即说明每一个元素的排名
order(y)#排序后在原始向量中的位置
#match和cut
z=c(1,1,3,4,2,3,4)
(num=letters[z])
x=c("b","c","a","d")
match(num,x)#num中的元素在x中的位置
x=sample(1:100,20,replace = T)
label=c("l1","l2","l3","l4")
cut(x,breaks = c(1,30,50,70,100),label=label)#数据进行分组分类
#字符串向量
nchar("hello")#字符串向量长度
substr("hello",1,2)#提取字符串某位置
paste(c("he","ll","o"),collapse = "")#按指定方式连接字符串
paste("a",1:4,sep = "_")
paste("a",1:4,collapse = "_")#sep是内部连接符，collapse是外部连接符
paste0("a",1:4)#连接方式默认为无缝连接
txt=c("rr","abc","你好")
grep("r",txt)#查找字符位置
grepl("r",txt)#判断字符是否存在
gsub("r","R",txt)#替换字符串某字符全部
sub("r","R",txt)#替换字符串某字符第一个

##矩阵
#创建及引用
(zero=matrix(0,nrow = 3,ncol = 3))#生成全为0的矩阵
(dig=diag(rep(1,4)))#生成对角线为1的对角矩阵
(M=matrix(1:12,nrow = 3,ncol = 4))#已有向量组成矩阵
(N=matrix(1:12,nrow = 3,ncol = 4,byrow = T))#按行的顺序生成矩阵
#矩阵基本操作
dim(M)#查看维度
nrow(M)
ncol(M)#查看行列数
M[1,2]
M[1:2,2:3]#引用
colnames(M)=paste0("x_",1:4)
rownames(M)=1:3;M#取行列名
rbind#按行拼接矩阵
cbind#按列拼接矩阵
#矩阵计算
A*/+/-B#对应元素相乘/相加/相减
A%*%B#矩阵相乘
crossprod(A,B)#A的转置和B相乘
tcrossprod(A,B)#A与B的转置相乘
t(A)#A的转置
solve(A)#A的逆
eigen(A)#A的特征值和特征向量
svd(A)#A的奇异值和两个正交阵
library(rARPACK)
svds()#rARPACK中快速svd分解的函数，比svd快
eigs()#rARPACK中快速计算特征值的函数，比eigen快
#稀疏矩阵
library(Matrix)
x=c(1:3,rep(0,5),6:9)
(m1=matrix(x,nrow = 3,ncol = 4))
(m2=Matrix(x,nrow = 3,ncol = 4,sparse = T))#生成稀疏矩阵方法1
m3=spMatrix(10,5,i=c(1,3:7),j=c(2,4,3,1:3),x=6*(1:6))#生成稀疏矩阵方法2
#两种矩阵计算区别
n=1000
m=sample(c(0,1),n^2,replace = T,prob = c(0.9,0.1))#0.9的概率抽到0，0.1的概率抽到1
m1=matrix(m,nrow=n,ncol = n);m1[1:6,1:6]
m2=Matrix(m,nrow = n,ncol = n,sparse = T);m2[1:6,1:6]
system.time(m1%*%t(m1))  
system.time(m2%*%t(m2))#稀疏矩阵的计算时间远小于普通矩阵的计算时间

##数组
(result=array(1:18,dim = c(3,3,2),dimnames = list(c("r1","r2","r3"),c("c1","c2","c3"),c("h1","h2"))))
m1=result[,,1]
m2=result[,,2]
(m1+m2)

##数据框
#创建数据框
a=c(1,2,3,4)
b=c(55,44,33,22)
x=c(1,1,4,4)
frame=data.frame(a,b,x);head(frame)
#读入数据
setwd("C:\\Users\\oreo\\Documents\\大三上\\r语言\\课堂\\")
movie=read.csv("电影数据.csv",header = T,fileEncoding = "UTF-8",stringsAsFactors = F)
head(movie)
#数据汇总
str(movie)
summary(movie)
#判断/转换数据框
is.data.frame()#判断数据框
as.data.frame(movie)#转换数据框
#数据框变大
prefer=1:19
movie$pre=prefer#数据框增列
(movie.star=merge(movie[1:3,],stars,by="star1"，all.x=T))#将movie和stars根据star1合并,all.x=T指取前一个数据框movie中的star1列的所有值做合并，匹配不到的赋值NA
#数据框变小
movie[3,]
movie[,"star1"]#引用
movie$name#用符号通过列名引用
movie[movie$type=="动作",]#选择动作电影
movie[movie$type=="动作"&movie$duration>100,]#放映时间大于100min的电影
movie_new=na.omit(movie)#保留完整观测的行（删除法）
movie[is.na(movie$duration),]$duration=mean(movie$duration,na.rm = T)#is.na判断NA所在位置，na.rm=T跳过缺失值
#数据框变序
movie=movie[order(movie$boxoffice,decreasing = T),];head(movie)#按票房排序
movie=movie[order(movie$type,movie$doubanscore,decreasing = T),];head(movie)#先按票房排序，再按豆瓣评分排序
#数据框变形
mwide=data.frame(name=c("SAS","R语言"),type=c("传统","新兴"),gf2013=c(300,100),gf2014=c(500,350),gf2015=c(1000,886))
colnames(mwide)[3:5]=gsub("gf","",colnames(mwide)[3:5])#改数据框列名
library(reshape)
(mlong=melt(mwide,id.vars=c("name","type")))#分散长表
mlong=rename(mlong,c(variable="year"))#改列名
mlong$year=as.numeric(mlong$year)
library(reshape2)
(mshort=dcast(mlong,name+type~year))#长表变宽表
colnames(mshort)=paste("X",1:5,sep="_")#批量命名
mlong1=mlong
mlong1$score=c(97,99,98,97,96,98)
(mshort1=dcast(mlong1,name+type~year,value.var = "score"))#设置value.var

##数据透视表ddply()
library(plyr)
popular_type=ddply(movie,.(type,duration),function(x){mean(x$doubanscore)});head(popular_type)#提取电影类型、时长，平均豆瓣得分
library(dplyr)
popular_type_grouped=group_by(movie,type)#将数据按类型分组
popular_type1=summarise(popular_type_grouped,mean_score=mean(doubanscore),max_score=max(doubanscore))#将数据按类型分组，计算平均得分
head(popular_type1)
popular_type2=movie%>%group_by(type)%>%summarise(mean_score=mean(doubanscore),max_score=max(doubanscore))#同上的第二种方法
head(popular_type2)

##list
#基本操作——查看
(x=list("abc",matrix(1,nrow = 3,ncol = 4),data.frame(x=1:4,y=paste0("boy_",1:4))))
(x=list(first=list(1:2),second=list(letters,list(matrix(1:4,nrow = 2,ncol = 2)))))
#引用，添加
x$first#利用名字引用元素
x[[1]]#利用序号引用元素
x[[3]]=matrix(1,2,3)#利用序号添加元素
x$new=1:5#利用名字添加元素
#列表中的**ply函数
y=list(y2014=36:33,y2015=32:35,y2016=30:27)
lapply(y,mean)#lapply：返回列表
sapply(y,mean)#sapply：返回向量或矩阵
z=list(y2014=rep(200,4),y2015=rep(100,4),y2016=rep(300,4))
(all=mapply("*",y,z))#mapply:列表相乘
(p=list(data.frame(r=rep(100,3)),data.frame(r=rep(200,3)),data.frame(r=rep(300,3))))
#do.call和Reduce
do.call(rbind,p)#对列表进行变形（连接列）
Reduce(rbind,p)#和上式作用相同
Reduce("+",p)#对应列表元素相加
(ls1=list(data.frame(ID=1:4,edu=letters[1:4]),data.frame(ID=1:3,sex=c("f","m","f")),data.frame(ID=2:4,like=c("m","m","m"))))
Reduce(merge,ls1)#将列表中相同的部分合并

###函数
##for循环函数
for(i in 1:5)
{
  print("hello")
}

x=2
B=100
for (i in 1:B) {
  x=x+2
}
##标准正态分布
n=100
set.seed(1)#设置种子，保证每次都按同样方式抽样（抽取具体数不同）
x=rnorm(n)#生成100个标准正态分布随机数
##for和rnorm结合
for (i in 1:B) {
  n=100
  x=rnorm(n)#求每次生成的100随机数的均值并输出
  print(mean(x))
}
y=c()
for (i in 1:10) {
  n=100
  x=rnorm(n)
  y[i]=mean(x)#将十此循环的均值分别放在y不同的位置
}
hist(y)#画出y的直方图
#方法1
set.seed(120)
b=10000
y=rep(0,b)
for (i in 1:b) {
  n=100
  x=rnorm(n)#正态分布
  y[i]=mean(x)
}
hist(y)

for (i in 1:b) {
  n=100
  x=rexp(n)#指数分布
  y[i]=mean(x)
}
hist(y)
#方法2
for (i in 1:b) {
  y[i]=mean(rbinom(n,1,0.5))#二项分布
}
hist(y)

for (i in 1:b) {
  y[i]=mean(runif(n,10,20))#均匀分布
}
hist(y)
##自定义函数
f=function(x)
{
  y=x^2
  return(y)#括号内字母不要和函数名重名
}
f(1)
f(1:10)

g=function(x)
{
  m1=mean(x)
  m2=median(x)
  m3=x[1:3]
  result=list(Mean=m1,Median=m2,three=m3)
  return(result)
}
g(c(1,2,3))

h=function(x,y)
{
  return(c(x+y,x-y))
}
h(1,2)
h(1:3,2:4)
#myplot:输入数值型数据，输出x的直方图和箱线图
par(mfrow=c(1,2))#将画布分为两部分
myplot=function(x)
{
  hist(x,main="")
  boxplot(x)#箱线图
}
myplot(rnorm(100))
par(mfrow=c(1,1))#将画布恢复成1*1

###数据描述
##数据的图表展示+描述性的统计量
##描述性结果的解读
##规范：1、图文穿插 2、逻辑：归纳分组 3、篇幅：有所取舍
##数据分析报告：1、背景介绍 2、数据介绍 3、数据的描述 4、建模（略） 5、结论建议
##Rmarkdown（推荐排版工具）

##1、MASS数据集：Boston
##2、ISLR数据集：AUto、Carseats Default Wage Hitters
##3、北京市二手房房价数据

install.packages("ISLR")
library(ISLR)
##描述性统计量
#1、平均水平：平均数、中位数（稳健性）、众数
mean(Carseats$Sales)
median(Carseats$Sales)#均值易受样本值影响，中位数不易
mode(Carseats$Sales)#pretty中的Mode计算众数

#2、离散程度：全距
#（1）全距=最大值-最小值
max()-min()
range()
#(2)四分位距：inter-quantile range=Q3-Q1
quantile(Carseats$Sales,c(0.25,0.5,0.75))
#(3)标准差standard、deviation、方差variance
var()#方差
sd()#标准差
#(4)离散系数CV：sd/mean
CV=sd/mean

#3、分布形态：偏度skewness、峰度kurtosis
library(psych)
describe(Carseats$Sales)#描述性统计

##定性数据描述
#频数frequency：频率=频数/总数
dim(Carseats)[1]#第一维度有多少行
length(Carseats$Sales)

###画图
setwd("C:\\Users\\oreo\\Documents\\大三上\\r语言\\课堂\\")
bj=read.csv("CH7北京市二手房数据.csv",header = T,fileEncoding = "GBK")
freq=table(bj$CATE)#table生成列联表，统计每个因子的频数
##美化
#1、排序
freq=sort(freq,decreasing = T)
barplot(freq)
#2、调整纵轴范围
barplot(freq,ylim = c(0,3000))
#3、横纵轴标题
barplot(freq,ylim = c(0,3000),ylab = "频数",xlab = "城区")
#4、横轴标签美化
barplot(freq,ylim = c(0,3000),ylab = "频数",xlab = "城区",cex.names = 0.8,names.arg = c("1","2","3","4","5","6"))#调整横轴大小和名称
#5、标注文本
P=barplot(freq,ylim = c(0,3000),ylab = "频数",xlab = "城区")
text(P,freq+60,freq)#调整柱状图数值位置
##避雷
#1、改颜色
barplot(freq,ylim = c(0,3000),ylab = "频数",xlab = "城区",col="blue")
#2、图标题
barplot(freq,ylim = c(0,3000),ylab = "频数",xlab = "城区",main = "二手房")
#3、坐标轴
x=c(98,97,96,95,94)
barplot(x,ylim = c(85,100))
#4、一点备注
barplot(freq,horiz = T,xlim = c(0,3200))#横向柱状图
##定量数据的可视化
#直方图histogram
x=rnorm(1000,0,1)
hist(x,main = "",ylab = "频数",xlab = "",breaks = 50)
#箱线图boxplot
boxplot(x)
boxplot(bj$price~bj$CATE)
bj$CATE=reorder(bj$CATE,bj$price,FUN = median)
boxplot(bj$price~bj$CATE,varwidth=T)#跟样本量成比例
#棘状图
spineplot(bj$CATE,as.factor(bj$school),xlab = "城区",ylab = "是否学区")
#重新排序
bj$CATE=reorder(bj$CATE,bj$school,mean)
