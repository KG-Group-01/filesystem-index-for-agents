setwd("D:/R")
#第五题
da=read.csv("建行原始数据.csv",sep=',',header=T)
shouyi=da[,5]*4.02*2000
da1=cbind(da[,c(1:5)],shouyi)
da2=da1[order(-da1$shouyi), ]  
jieguo=da2[100*0.95,6]
print(jieguo)

#第六题
abc=numeric(100)
for (j in 1:100){
random_vars = rnorm(100, mean = 0, sd = 1)
St_1=numeric(100)  
St_0=numeric(100)  
St_0[1]=4.02
St_1[1]=4.02*(1+0.0005*random_vars[1])
for (i in 2:100) {
  St_1[i]=St_1[i-1]*(1+0.0005*random_vars[i])
  St_0[i]=St_0[i-1]*(1+0.0005*random_vars[i-1])
}
abc[j]=St_1[100]
}
shouyi2=(4.02-abc)*2000
shouyi3=shouyi2[order(-shouyi2)]
jieguo2=shouyi3[100*0.95]
print(jieguo2)
