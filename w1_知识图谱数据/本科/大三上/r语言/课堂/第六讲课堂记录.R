#拼接
paste(c("shuangshiyi","shige","smjieri"),collapse="-")
paste(1:4,collapse="-")
paste("A",1:4,sep="")
paste("A",1:4,sep="",collapse="-")
#无空格
paste0("A",1:4)

txt=c("R","课程","双十一","返家")
grep("R",txt)#判断向量中某数位置
grepl("R",txt)#判断向量中是否存在某数
movie=read.csv()

gsub()#替换
gsub("R","r",txt)

salary=c("22w","30w","40w","50w")
salary0=gsub("w","0000",salary)
salary1=as.numeric(salary0)

txt=c("r语言r语言","R language")
sub("r语言","R language",txt)
gsub("r语言","R language",txt)


(matrix(1:9,nrow=3,ncol=3,byrow=T))
(diag(rep(1,4)))
diag(1,nrow=4,ncol=4)
M=matrix(c(1,4,3,2,3,6),nrow=2,ncol=3)
diag(1:4)
diag(c(1,2,4,3))

dim(M)#矩阵维度
nrow(M)
ncol(M)
nchar()
M[1:2,2:3]#提取
colnames(M)=paste0("x_",1:3)#给矩阵行命名
rownames(M)
M

A=matrix(1:9,nrow=3,ncol=3,byrow=T)
B=diag(11:13)
rbind(A,B)#行的合并
cbind(A,B)#列的合并
A+B
A-B
A%*%B#乘法
A*B#点乘
solve(B)#矩阵的逆
t(A)#转置
eigen(A)#特征值
svd(A)#奇异值

library(rARPACK)
T=matrix(1:1000000,1000,1000)
system.time(svd(T))#计算运行时间
system.time(svds(T,5))
system.time(eigen(T))
system.time(eigs(T,5))

#作业
paste(c("A","B","C","D"),c(1,2,3,4))
paste(c("A","B","C","D"),c(1,2,3,4),sep="_")
paste(c("A","B","C","D"),c(1,2,3,4),collapse="_")
paste(c("A","B","C","D"),c(1,2,3,4),sep="_",collapse="|")
