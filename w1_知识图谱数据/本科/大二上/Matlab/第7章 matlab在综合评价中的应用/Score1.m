clear,clc
A=xlsread('2018年');%读取数据
[m,n]=size(A);%获取数据的行数与列数
C=[];%设置空矩阵，存放标准化后的元素
k=log(m);
for j=1:n
    if j==1||j==25||j==26||j==27
    C(:,j)=(max(A(:,j))-A(:,j))/(max(A(:,j))-min(A(:,j)));%标准化负向指标   
    else
    C(:,j)=(A(:,j)-min(A(:,j)))/(max(A(:,j))-min(A(:,j)));%标准化正向指标
    end
end
P=C./sum(repmat(sum(C),30,1));
for i=1:m
    for j=1:n
        if P(i,j)==0
            P(i,j)=1;
        end
    end
end
E=-k*sum(P.*log(P));%求第j项指标的熵值
d=1-E;%计算信息熵的冗余度
w=d/sum(d);%计算各项指标的权重
W=repmat(w,30,1);%将权重平铺为30行1列的矩阵
Score1=sum(W.*C,2);%求熵权法赋权法下，每个省份的得分，2表示对矩阵按照行求和
xlswrite('D:\score1.xlsx',Score1)%将Sore1写入excel中
