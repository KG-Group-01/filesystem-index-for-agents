clear,clc
A=xlsread('2018年');%读取数据
[m,n]=size(A);%获取数据的行数与列数
C=[];%设置空矩阵，存放标准化后的元素
for j=1:n
    if j==1||j==25||j==26||j==27
    C(:,j)=(max(A(:,j))-A(:,j))/(max(A(:,j))-min(A(:,j)));%标准化负向指标   
    else
    C(:,j)=(A(:,j)-min(A(:,j)))/(max(A(:,j))-min(A(:,j)));%标准化正向指标
    end
end
w=1/n;
W=repmat(w,m,n);%将权重平铺为m行n列的矩阵
Score3=sum(W.*C,2);%求熵权法赋权法下，每个省份的得分，2表示对矩阵按照行求和
xlswrite('D:\score3.xlsx',Score3)%将Sore3写入excel中
