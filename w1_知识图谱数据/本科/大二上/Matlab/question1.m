A=xlsread('2018年');
[m,n]=size(A);
C=[];
k=log(m);
for j=1:n
    if j==1||j==25||j==26||j==27
        C(:,j)=(max(A(:,j))-A(:,j))/(max(A(:,j))-min(A(:,j)))
    else
        C(:,j)=(A(:,j)-min(A(:,j)))/(max(A(:,j))-min(A(:,j)))
    end
end
P=[];
P(i,j)=C(i,j)./repmat(sum(C),30,1);
for i=1:m
    for j=1:n
        if P(i,j)==0
            P(i,j)=1;
        end
    end
end
E=-k*sum(P.*log(P));
d=1-E;
w=d/sum(d);
W=repmat(w,30,1);
score1=sum(W.*C,2);
xlswrite('C:\Users\oreo\OneDrive\文档\question1.xlsx',score1)
%%score2
A=xlsread('2019年');
[m,n]=size(A);
C=[];
for j=1:n
    if j==1||j==25||j==26||j==27
        C(:,j)=(max(A(:,j))-A(:,j))/(max(A(:,j))-min(A(:,j)))
    else
        C(:,j)=(A(:,j)-min(A(:,j)))/(max(A(:,j))-min(A(:,j)))
    end
end
sigma=std(C);
rho=corr(C);
rho1=sum(1-rho);
w=(sigma.*rho1)/sum(sigma.*rho1);
W=repmat(w,30,1);
score2=sum(W.*C,2);
xlswrite('C:\Users\oreo\OneDrive\文档\question1.xlsx',score2,2)